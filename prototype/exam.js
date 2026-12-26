/* 考务管理教务端第一版：本地 mock 主流程。不读写学校现网。 */
const EXAM_PAGE_IDS = new Set([
  'exam-setting',
  'exam-arrange',
  'exam-room',
  'exam-invigilate',
  'exam-invigilator',
  'exam-seat',
  'exam-hall',
  'exam-check',
  'exam-query',
  'exam-status'
]);

const EXAM_STATUS_CODES = ['DE', 'AB', 'CH', 'DP', 'TR', 'EAC'];
const EXAM_WEEKDAYS = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];

let EXAM_STORE = null;
let examEditingClassId = '';
let examAssigningClassId = '';
let examInvigilateClassId = '';
let examSeatFocusKey = '';
const examArrangeSelectedIds = new Set();
const examGenerateSelectedIds = new Set();
let examGenerateBatchId = '';

function examEsc(value) {
  return typeof escapeHtml === 'function' ? escapeHtml(value) : String(value ?? '');
}

const EXAM_PAGE_META = {
  'exam-setting': { title: '设置', desc: '维护期末考试批次、教务编辑截止时间、师生查询时间窗、发布与锁定' },
  'exam-arrange': { title: '考试', desc: '仅成绩构成含 Final Exam 的课程组进入集中期末排考；无课程组维度时以课程班代组。期中考试不在此排考' },
  'exam-room': { title: '考场', desc: '按教室考试座位数排考场，不按上课座位数' },
  'exam-invigilate': { title: '监考', desc: '从监考人员库为已排课程班安排监考' },
  'exam-invigilator': { title: '监考人员', desc: '全校教职工监考库，不限任课教师' },
  'exam-seat': { title: '座位', desc: '按考试日期、时段、考场查看座位；同一考场多班时座位号连续' },
  'exam-hall': { title: '大考场', desc: '同一考场同一时段可安排多个课程班，座位号跨班连续' },
  'exam-check': { title: '检查', desc: '课程班名单若在排考后改过，需要重新确认考场' },
  'exam-query': { title: '查询', desc: '教务视角查看已发布且在查询时间窗内的考试安排' },
  'exam-status': { title: '考试情况', desc: '按学生记录考试异常状态；本版只展示现网代码，不提供申诉或缴费' }
};

/** 状态标签：按文案选 ly-tag 色系，列表列内左对齐 */
function examTag(text, kind) {
  return `<span class="ly-tag ly-tag-${kind}">${examEsc(text)}</span>`;
}

/** 操作列：主色文字链，多项用 | 分隔；danger 项用红色，如删除 */
function examOps(items) {
  const html = items.map((item, idx) => {
    const sep = idx ? '<span class="ly-handle-sep">|</span>' : '';
    const dangerClass = item.danger ? ' class="is-danger"' : '';
    return `${sep}<button type="button"${dangerClass} onclick="${item.onclick}">${examEsc(item.label)}</button>`;
  }).join('');
  return `<td class="ly-ops"><div class="ly-handle">${html}</div></td>`;
}

/* 弃用：仅回写条数、不能翻页。原因：考务列表改为 ly 分页器 + 条数 + 跳页
function examSetPager(pagerId, count) {
  const el = document.getElementById(pagerId);
  if (!el) return;
  el.textContent = count ? `当前 1–${count} 条 总数 ${count} 条` : '当前 0 条 总数 0 条';
}
*/

const EXAM_PAGER_SIZE_OPTIONS = [10, 15, 20];
const examPagerState = {};
const examSortState = {};
const EXAM_SORT_SVG = '<svg class="ly-th-ico ly-th-ico-sort" viewBox="0 0 12 12" width="12" height="12" fill="currentColor" aria-hidden="true"><path class="ly-th-sort-up" d="M6 1.75 8.6 4.6H3.4L6 1.75z"/><path class="ly-th-sort-down" d="M6 10.25 3.4 7.4h5.2L6 10.25z"/></svg>';
const EXAM_SORT_SKIP_LABELS = new Set(['检查说明']);
const EXAM_LIST_BODY_KEY = {
  'exam-setting-body': 'exam-setting',
  'exam-arrange-body': 'exam-arrange',
  'exam-generate-body': 'exam-generate',
  'exam-room-body': 'exam-room',
  'exam-invigilate-body': 'exam-invigilate',
  'exam-invigilator-body': 'exam-invigilator',
  'exam-seat-body': 'exam-seat',
  'exam-hall-body': 'exam-hall',
  'exam-check-body': 'exam-check',
  'exam-query-body': 'exam-query',
  'exam-status-body': 'exam-status'
};
const EXAM_PAGER_RENDER = {
  'exam-setting': () => renderExamSettingPage(),
  'exam-arrange': () => renderExamArrangePage(),
  'exam-generate': () => renderExamGeneratePicker(),
  'exam-room': () => renderExamRoomPage(),
  'exam-invigilate': () => renderExamInvigilatePage(),
  'exam-invigilator': () => renderExamInvigilatorPage(),
  'exam-seat': () => renderExamSeatPage(),
  'exam-hall': () => renderExamHallPage(),
  'exam-check': () => renderExamCheckPage(),
  'exam-query': () => renderExamQueryPage(),
  'exam-status': () => renderExamStatusPage()
};

/** 读取某张考务列表的页码 / 每页条数，缺省 10 条/页 */
function examGetPager(listKey) {
  if (!examPagerState[listKey]) examPagerState[listKey] = { page: 1, pageSize: 10 };
  return examPagerState[listKey];
}

/** 查询 / 重置后回到第 1 页，避免停在空页 */
function examResetPager(listKey) {
  examGetPager(listKey).page = 1;
}

/** 考务列表第二行筛选：展开 / 收起，默认收起 */
function toggleExamQueryMore(btn) {
  const host = btn?.closest?.('.ly-exam-query');
  if (!host || !btn) return;
  const open = host.classList.toggle('is-open');
  btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  btn.setAttribute('aria-label', open ? '收起筛选' : '展开筛选');
}

/** 空值统一视为无数据，排序时沉底 */
function examSortValueEmpty(value) {
  return value == null || value === '' || value === '—';
}

/** 比较两个排序值：数字按数值，其余按中文环境字符串 */
function examCompareSortValue(a, b, dir) {
  const emptyA = examSortValueEmpty(a);
  const emptyB = examSortValueEmpty(b);
  if (emptyA && emptyB) return 0;
  if (emptyA) return 1;
  if (emptyB) return -1;
  const numA = typeof a === 'number' ? a : Number(a);
  const numB = typeof b === 'number' ? b : Number(b);
  let result = 0;
  if (Number.isFinite(numA) && Number.isFinite(numB) && String(a).trim() !== '' && String(b).trim() !== '') {
    result = numA - numB;
  } else {
    result = String(a).localeCompare(String(b), 'zh-CN', { numeric: true, sensitivity: 'base' });
  }
  return dir === 'desc' ? -result : result;
}

/** 按当前列表排序状态重排；未选列时保持原顺序 */
function examSortedRows(listKey, rows, getters) {
  const st = examSortState[listKey];
  if (!st?.field || st.dir === 'none' || !getters?.[st.field]) return rows;
  return rows.slice().sort((left, right) => examCompareSortValue(getters[st.field](left), getters[st.field](right), st.dir));
}

/** 把可排序列表头升级为 ly 上下三角按钮；勾选列、操作列、说明列不加 */
function examEnsureSortHeaders() {
  document.querySelectorAll('#ly-exam-app .ly-table table, #modal-exam-generate .ly-table table').forEach(table => {
    const bodyId = table.querySelector('tbody')?.id || '';
    const listKey = EXAM_LIST_BODY_KEY[bodyId];
    if (!listKey) return;
    table.querySelectorAll('thead th').forEach(th => {
      if (th.classList.contains('ly-col-check') || th.classList.contains('ly-ops')) return;
      const label = (th.dataset.examLabel || th.textContent || '').trim();
      // 检查说明是固定提示；大考场座位号是拼接串，都不按单值排序
      if (!label || EXAM_SORT_SKIP_LABELS.has(label) || (listKey === 'exam-hall' && label === '座位号')) return;
      th.dataset.examLabel = label;
      const field = th.dataset.examField || label;
      th.dataset.examField = field;
      let btn = th.querySelector('.ly-th-sort');
      if (!btn) {
        th.innerHTML = `<button type="button" class="ly-th ly-th-sort" data-sort="none" aria-label="按${examEsc(label)}排序" onclick="toggleExamListSort('${listKey}', '${field.replace(/'/g, '')}')">${examEsc(label)}${EXAM_SORT_SVG}</button>`;
        btn = th.querySelector('.ly-th-sort');
      }
      const st = examSortState[listKey];
      btn?.setAttribute('data-sort', st?.field === field ? st.dir : 'none');
    });
  });
}

/** 点击表头：无序 → 升序 → 降序 → 无序，同时仅一列生效 */
function toggleExamListSort(listKey, field) {
  const cur = examSortState[listKey];
  let dir = 'asc';
  if (cur?.field === field) dir = cur.dir === 'asc' ? 'desc' : cur.dir === 'desc' ? 'none' : 'asc';
  examSortState[listKey] = { field: dir === 'none' ? '' : field, dir };
  if (listKey !== 'exam-generate') examResetPager(listKey);
  (EXAM_PAGER_RENDER[listKey] || (() => {}))();
}

/** 考试安排 / 生成候选共用的课程组行排序字段 */
function examClassSortGetters() {
  return {
    '负责人': row => row.officer || '',
    '课程号': row => row.courseCode || '',
    '课程班': row => row.className || '',
    '课程组': row => examGroupLabel(row),
    '任课教师': row => examInstructorNames(row.instructor).join(' '),
    '人数': row => examEnrolledCount(row),
    '时长': row => Number(row.durationMin) || 120,
    '开闭卷': row => row.paperMode || 'Closed Book',
    '考试日期': row => row.examDate || '',
    '周次': row => row.weekNo || '',
    '星期': row => examWeekdayLabel(row.examDate),
    '考试时间': row => `${row.examDate || ''} ${row.examTime || ''}`.trim(),
    '节次': row => row.period || '',
    '教室类型': row => row.classroomType || '',
    '监考要求': row => row.invigilateRequired || '',
    '审核状态': row => row.reviewStatus || '',
    '试卷号': row => row.paperNo || '',
    '考场': row => examGetRoom(row.roomId)?.name || '',
    '考试座位': row => examGetRoom(row.roomId)?.examSeats ?? '',
    '合班/分班': row => row.mergeSplit || '',
    '合分': row => examMergeSplitLabel(row),
    '学分': row => row.credits ?? '',
    '课程代码': row => row.courseCode || '',
    '课程班名称': row => row.className || '',
    '修课人数': row => examEnrolledCount(row),
    '考试时长': row => Number(row.durationMin) || 120,
    '考核方式': row => row.paperMode || '',
    '周数': row => row.weekNo || '',
    '状态': row => row.reviewStatus || '',
    '试卷编号': row => row.paperNo || '',
    '监考': row => examInvigilatorNames(row.invigilatorIds),
    'ID': row => examDisplayId(row),
    '考试开始时间': row => `${row.examDate || ''} ${String(row.examTime || '').slice(0, 5)}`.trim(),
    '最后修改时间': row => row.rosterUpdatedAt || row.arrangeUpdatedAt || ''
  };
}

/** 按当前页切片列表，并校正越界页码 */
function examPaginateRows(listKey, rows) {
  const st = examGetPager(listKey);
  const pageSize = EXAM_PAGER_SIZE_OPTIONS.includes(st.pageSize) ? st.pageSize : 10;
  st.pageSize = pageSize;
  const total = rows.length;
  const totalPages = Math.max(1, Math.ceil(total / pageSize) || 1);
  if (st.page > totalPages) st.page = totalPages;
  if (st.page < 1) st.page = 1;
  const start = (st.page - 1) * pageSize;
  return {
    total,
    page: st.page,
    pageSize,
    totalPages,
    items: rows.slice(start, start + pageSize),
    from: total ? start + 1 : 0,
    to: Math.min(start + pageSize, total)
  };
}

/** 翻到指定页后重绘对应列表 */
function examGoPager(listKey, page) {
  examGetPager(listKey).page = Math.max(1, Number(page) || 1);
  (EXAM_PAGER_RENDER[listKey] || (() => {}))();
}

/** 改每页条数后回到第 1 页再重绘 */
function examSetPagerSize(listKey, size) {
  const n = Number(size);
  if (!EXAM_PAGER_SIZE_OPTIONS.includes(n)) return;
  const st = examGetPager(listKey);
  st.pageSize = n;
  st.page = 1;
  (EXAM_PAGER_RENDER[listKey] || (() => {}))();
}

/** 跳页输入：回车或失焦后落到合法页码 */
function examJumpPager(listKey, value) {
  const st = examGetPager(listKey);
  examGoPager(listKey, value || st.page);
}

/** 回写 ly 分页条：左统计，右上一页 / 页码 / 下一页 / 条数 / 跳页 */
function examSetPager(pagerId, listKey, paged) {
  const summary = document.getElementById(pagerId);
  const wrap = summary?.closest('.ly-pager');
  if (!wrap) return;
  const pageBtns = [];
  for (let i = 1; i <= paged.totalPages; i++) {
    if (paged.totalPages <= 7 || i === 1 || i === paged.totalPages || Math.abs(i - paged.page) <= 1) {
      pageBtns.push(i);
    } else if (pageBtns[pageBtns.length - 1] !== '…') {
      pageBtns.push('…');
    }
  }
  wrap.innerHTML = `
    <span class="ly-pager-summary" id="${pagerId}">当前 ${paged.from}–${paged.to} 条 总数 ${paged.total} 条</span>
    <div class="ly-pager-controls">
      <button type="button" class="ly-btn" ${paged.page <= 1 ? 'disabled' : ''} onclick="examGoPager('${listKey}', ${paged.page - 1})">上一页</button>
      ${pageBtns.map(p => p === '…'
        ? '<span>…</span>'
        : `<button type="button" class="ly-btn${p === paged.page ? ' ly-btn-primary' : ''}" ${p === paged.page ? 'aria-current="page"' : ''} onclick="examGoPager('${listKey}', ${p})">${p}</button>`
      ).join('')}
      <button type="button" class="ly-btn" ${paged.page >= paged.totalPages ? 'disabled' : ''} onclick="examGoPager('${listKey}', ${paged.page + 1})">下一页</button>
      <label class="ly-field ly-field-select">
        <select aria-label="每页条数" onchange="examSetPagerSize('${listKey}', this.value)">
          ${EXAM_PAGER_SIZE_OPTIONS.map(n => `<option value="${n}"${n === paged.pageSize ? ' selected' : ''}>${n} 条/页</option>`).join('')}
        </select>
      </label>
      <label class="ly-field ly-field-input">
        <input type="text" inputmode="numeric" value="${paged.page}" aria-label="跳至页" onchange="examJumpPager('${listKey}', this.value)" onkeydown="if(event.key==='Enter'){event.preventDefault();examJumpPager('${listKey}', this.value)}" />
      </label>
    </div>
  `;
}

/** 同步考务 ly 壳的页头、面包屑和侧栏选中 */
function syncExamLyChrome(pageId) {
  const meta = EXAM_PAGE_META[pageId];
  if (!meta) return;
  const titleEl = document.getElementById('ly-exam-page-title');
  const descEl = document.getElementById('ly-exam-page-desc');
  const crumbEl = document.getElementById('ly-exam-breadcrumb');
  if (titleEl) titleEl.textContent = meta.title;
  if (descEl) descEl.textContent = meta.desc;
  if (crumbEl) crumbEl.innerHTML = `当前位置：考试管理 / <strong>${examEsc(meta.title)}</strong>`;
  document.querySelectorAll('#ly-exam-app .ly-nav-item').forEach(item => {
    item.classList.toggle('is-current', item.dataset.page === pageId);
  });
}

/** 打开考务抽屉：遮罩 + 对应 ly-drawer */
function openExamDrawer(id) {
  closeExamDrawer();
  document.getElementById('ly-exam-mask')?.removeAttribute('hidden');
  document.getElementById(id)?.removeAttribute('hidden');
}

/** 关闭考务抽屉；不传 id 时关掉全部考务抽屉 */
function closeExamDrawer(id) {
  const ids = id
    ? [id]
    : ['modal-exam-batch', 'modal-exam-arrange', 'modal-exam-room', 'modal-exam-invigilate', 'modal-exam-generate', 'modal-exam-history'];
  ids.forEach(drawerId => document.getElementById(drawerId)?.setAttribute('hidden', ''));
  const anyOpen = ['modal-exam-batch', 'modal-exam-arrange', 'modal-exam-room', 'modal-exam-invigilate', 'modal-exam-generate', 'modal-exam-history']
    .some(drawerId => !document.getElementById(drawerId)?.hasAttribute('hidden'));
  if (!anyOpen) document.getElementById('ly-exam-mask')?.setAttribute('hidden', '');
}

document.getElementById('ly-exam-mask')?.addEventListener('click', () => closeExamDrawer());

function examToday() {
  return '2026-12-26';
}

function examWeekdayLabel(dateStr) {
  if (!dateStr) return '—';
  const d = new Date(`${dateStr}T00:00:00`);
  if (Number.isNaN(d.getTime())) return '—';
  return EXAM_WEEKDAYS[d.getDay()];
}

/** 合分展示对齐原系统：未合拆时显示「正常」 */
function examMergeSplitLabel(row) {
  const value = String(row?.mergeSplit || '').trim();
  if (!value || value === '独立班' || value === '正常') return '正常';
  if (value.includes('合')) return '合班';
  if (value.includes('分')) return '分班';
  return value;
}

/** 重置一组筛选控件 */
function examClearFilterIds(ids) {
  (ids || []).forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = '';
  });
}

/** 按当前批次已生成行填充负责人 / 日期 / 教师等下拉 */
function examFillClassFilterOptions(prefix, batchId) {
  const rows = examGeneratedClasses(batchId);
  examFillSelectOptions(`${prefix}-filter-officer`, rows.map(r => r.officer));
  examFillSelectOptions(`${prefix}-filter-date`, rows.map(r => r.examDate).sort());
  examFillSelectOptions(`${prefix}-filter-teacher`, rows.flatMap(r => examInstructorNames(r.instructor)));
  examFillSelectOptions(`${prefix}-filter-week`, rows.map(r => r.weekNo).filter(Boolean));
  examFillSelectOptions(`${prefix}-filter-room-type`, rows.map(r => r.classroomType));
}

function examClassFilterIds(prefix) {
  return {
    officer: examFilterValue(`${prefix}-filter-officer`),
    date: examFilterValue(`${prefix}-filter-date`),
    slot: examFilterValue(`${prefix}-filter-slot`),
    code: examFilterValue(`${prefix}-filter-code`),
    group: examFilterValue(`${prefix}-filter-group`),
    teacher: examFilterValue(`${prefix}-filter-teacher`),
    mode: examFilterValue(`${prefix}-filter-mode`),
    status: examFilterValue(`${prefix}-filter-status`),
    paper: examFilterValue(`${prefix}-filter-paper`),
    merge: examFilterValue(`${prefix}-filter-merge`),
    week: examFilterValue(`${prefix}-filter-week`),
    weekday: examFilterValue(`${prefix}-filter-weekday`),
    roomType: examFilterValue(`${prefix}-filter-room-type`),
    kw: examFilterValue(`${prefix}-filter-kw`)
  };
}

/** 写入修改记录，供设置 / 考试 / 考试情况页查看 */
function examPushHistory(scope, text) {
  if (!EXAM_STORE) return;
  if (!EXAM_STORE.historyRows) EXAM_STORE.historyRows = [];
  EXAM_STORE.historyRows.unshift({
    scope,
    time: `${examToday()} 15:00:00`,
    actor: '教务处',
    text
  });
}

function examClassHasFinalExam(row) {
  // 第一版只认成绩构成是否含 Final Exam，不看开课预留字段 isExamScheduled
  return (row?.gradeComposition || []).some(item => String(item).trim() === 'Final Exam');
}

function examGetBatch(batchId) {
  return (EXAM_STORE?.batches || []).find(b => b.id === batchId) || null;
}

function examCurrentBatch() {
  return examGetBatch(EXAM_STORE?.currentBatchId) || EXAM_STORE?.batches?.[0] || null;
}

function examGetClass(classId) {
  return (EXAM_STORE?.classes || []).find(c => c.id === classId) || null;
}

function examGetRoom(roomId) {
  return (EXAM_STORE?.rooms || []).find(r => r.id === roomId) || null;
}

function examGeneratedClasses(batchId) {
  ensureExamStore();
  const bid = batchId || EXAM_STORE?.currentBatchId;
  // 考试页点「生成」后才进入排考列表；未生成的开课课程班不直接出现
  return (EXAM_STORE?.classes || []).filter(c => c.batchId === bid && c.generated && examClassHasFinalExam(c));
}

/** 批次是否还留有排考信息：已生成考试行及其考场、座位、监考都挂在这些行上 */
function examBatchHasArrangeInfo(batchId) {
  return examGeneratedClasses(batchId).length > 0;
}

/** 任课教师拆成名单：开课里多人用顿号拼接，列表改为一人一行 */
function examInstructorNames(instructor) {
  return String(instructor || '')
    .split(/[、,，]/)
    .map(name => name.trim())
    .filter(Boolean);
}

/** 列表单元格：一名教师一行，不用顿号拼在一起 */
function examInstructorHtml(instructor) {
  const names = examInstructorNames(instructor);
  if (!names.length) return '—';
  return `<div class="ly-exam-instructor">${names.map(name => `<div>${examEsc(name)}</div>`).join('')}</div>`;
}

/** 课程组展示：有组用组名；原系统无组维度时用课程班代组 */
function examGroupLabel(row) {
  return String(row?.groupName || row?.className || '').trim() || '—';
}

/** 从开课任务安排取某一课程组的任课教师，多名仍用顿号暂存，列表再拆行 */
function examOfferingGroupInstructor(sec, group) {
  const names = [];
  (sec?.groupAssignments || []).forEach(row => {
    const ids = [...(row.groupIds || []), row.groupId].filter(Boolean);
    if (ids.length && group?.id && !ids.includes(group.id)) return;
    (row.teachers || []).forEach(teacher => {
      const name = String(typeof teacher === 'string' ? teacher : (teacher?.name || '')).trim();
      if (name && !names.includes(name)) names.push(name);
    });
  });
  return names.join('、') || sec?.teachers || '—';
}

/** 演示名单按课程组切开，避免各组共用同一批学生 */
function examSplitRosterByGroup(prefix, names, groupIndex, groupCount) {
  const picked = names.filter((_, idx) => idx % Math.max(groupCount, 1) === groupIndex);
  const rosterNames = picked.length ? picked : names.slice(0, 2);
  return examMakeRoster(`${prefix}G${groupIndex + 1}`, rosterNames);
}

function examClassRowId(sourceId, batchId) {
  return `${sourceId}__${batchId}`;
}

function examEnrolledCount(row) {
  return (row?.roster || []).filter(s => !s.withdrawn).length;
}

function examCloneRooms() {
  const pool = Array.isArray(MOCK_CLASSROOM_POOL) ? MOCK_CLASSROOM_POOL : [];
  const rooms = pool.map(r => ({
    id: r.id,
    name: r.classroom || r.classroomNo,
    type: r.classroomType,
    capacity: r.capacity,
    examSeats: r.examSeats,
    largeHall: false
  }));
  // 现网大考场可一座多班；本仓库教室表暂无 LY3，单独补考试用大考场
  rooms.push({
    id: 'exam-ly3-gf',
    name: 'LY3 Ground Floor',
    type: 'Lecture Hall',
    capacity: 800,
    examSeats: 660,
    largeHall: true
  });
  return rooms;
}

function examMakeRoster(prefix, names) {
  const programmes = ['Mathematics', 'Finance', 'Software Engineering', 'Chemical Engineering'];
  return names.map((name, idx) => ({
    studentNo: `${prefix}${String(idx + 1).padStart(3, '0')}`,
    name,
    withdrawn: false,
    // 查询 / 考试情况要对齐原系统的专业、批次、性别、学籍异动
    programme: programmes[idx % programmes.length],
    intake: '202609',
    gender: idx % 2 ? 'Female' : 'Male',
    changeStatus: '无'
  }));
}

/** 考试时段：按开始时间归到上午 / 中午 / 下午 / 晚上，供筛选栏使用 */
function examSlotOf(timeText) {
  const start = String(timeText || '').slice(0, 5);
  if (!start) return '';
  if (start < '12:00') return '上午';
  if (start < '14:00') return '中午';
  if (start < '18:00') return '下午';
  return '晚上';
}

/** 列表展示用短 ID：原型没有现网流水号，用稳定序号代替 */
function examDisplayId(row, idx) {
  if (row?.displayId) return row.displayId;
  const raw = String(row?.id || idx + 1).replace(/\D/g, '');
  return raw.slice(-4) || String(idx + 1);
}

/** 教室名前缀当作教学楼，如 A4#102 -> A4 */
function examRoomBuilding(room) {
  const name = String(room?.name || '');
  const hit = name.match(/^([A-Za-z]+\d*)/);
  return hit ? hit[1] : (name.split(/\s+/)[0] || '');
}

/** 下拉选项：保留当前值，避免重绘后筛选被清空 */
function examFillSelectOptions(selectId, values, emptyLabel) {
  const sel = document.getElementById(selectId);
  if (!sel) return;
  const cur = sel.value;
  const uniq = [...new Set((values || []).map(v => String(v || '').trim()).filter(Boolean))];
  sel.innerHTML = `<option value="">${examEsc(emptyLabel || '全部')}</option>` +
    uniq.map(v => `<option value="${examEsc(v)}">${examEsc(v)}</option>`).join('');
  sel.value = uniq.includes(cur) ? cur : '';
}

function examFilterValue(id) {
  return document.getElementById(id)?.value || '';
}

/** 课程班行通用筛选：负责人、日期、时段、课程、课程组、教师、考核、状态、编号、关键词 */
function examMatchClassFilters(row, ids) {
  if (ids.officer && row.officer !== ids.officer) return false;
  if (ids.date && row.examDate !== ids.date) return false;
  if (ids.slot && examSlotOf(row.examTime) !== ids.slot) return false;
  if (ids.code && !examMatchText(row.courseCode, ids.code) && !examMatchText(row.className, ids.code)) return false;
  if (ids.group && !examMatchText(examGroupLabel(row), ids.group)) return false;
  if (ids.teacher && !examInstructorNames(row.instructor).some(n => n === ids.teacher) && row.instructor !== ids.teacher) return false;
  if (ids.mode && row.paperMode !== ids.mode) return false;
  if (ids.status && row.reviewStatus !== ids.status) return false;
  if (ids.paper === 'yes' && !row.paperNo) return false;
  if (ids.paper === 'no' && row.paperNo) return false;
  if (ids.merge && examMergeSplitLabel(row) !== ids.merge) return false;
  if (ids.week && String(row.weekNo || '') !== ids.week) return false;
  if (ids.weekday && examWeekdayLabel(row.examDate) !== ids.weekday) return false;
  if (ids.roomType && row.classroomType !== ids.roomType) return false;
  if (ids.kw) {
    const blob = `${row.courseCode} ${row.className} ${examGroupLabel(row)} ${row.instructor}`;
    if (!examMatchText(blob, ids.kw)) return false;
  }
  return true;
}

function examInvigilatorNameAt(ids, idx) {
  const id = (ids || [])[idx];
  return EXAM_STORE.invigilators.find(p => p.id === id)?.name || '—';
}

function examFindRosterStudent(row, studentNo) {
  return (row?.roster || []).find(s => s.studentNo === studentNo) || null;
}

function examTryOfferingSources() {
  const sections = COURSE_OFFERING_PLAN_STORE?.sections || [];
  // 弃用：按课程班整班进入排考。原因：考试以课程组为单位，有组则按组拆行
  // return sections.slice(0, 6).map((sec, idx) => { ... 一班一条 ... });
  return sections.slice(0, 6).flatMap((sec, idx) => {
    const composition = idx % 3 === 2
      ? ['Continuous Assessment']
      : (idx % 3 === 1 ? ['Continuous Assessment', 'Final Exam', 'Mid-term Exam'] : ['Continuous Assessment', 'Final Exam']);
    const className = sec.name || sec.courseName || sec.teachingClassNo || `课程班 ${idx + 1}`;
    const groups = (sec.groups || []).length
      ? sec.groups
      : [{ id: '', name: className }]; // 无课程组维度时以课程班代组
    const demoNames = ['陈一', '林二', '黄三', '吴四', '郑五', '蔡六'];
    return groups.map((group, gIdx) => ({
      id: `off-${sec.id || idx}-${group.id || 'class'}`,
      courseCode: sec.code || sec.courseCode || `OFF${idx + 1}`,
      className,
      groupId: group.id || '',
      groupName: group.name || className,
      instructor: examOfferingGroupInstructor(sec, group),
      credits: sec.credits ?? '',
      officer: '教务处',
      isExamScheduled: sec.isExamScheduled || 'yes',
      gradeComposition: composition,
      roster: examSplitRosterByGroup(`XMUM26${idx}`, demoNames, gIdx, groups.length)
    }));
  });
}

function examFixtureSources() {
  return [
    {
      id: 'cls-mat211',
      courseCode: 'MAT211',
      className: 'MAT211 Abstract Algebra I (01)',
      groupName: 'MAT211 Abstract Algebra I (01)', // 无课程组维度时以课程班代组
      instructor: 'Dr. Tan',
      credits: 4,
      officer: '教务处',
      isExamScheduled: 'yes',
      gradeComposition: ['Continuous Assessment', 'Final Exam'],
      roster: examMakeRoster('MXA26', ['陈一', '林二', '黄三', '吴四', '郑五', '蔡六', '王国', '李明'])
    },
    {
      id: 'cls-acc312',
      courseCode: 'ACC312',
      className: 'ACC312 Auditing (01)',
      groupName: 'ACC312 Auditing (01)', // 无课程组维度时以课程班代组
      instructor: 'Dr. Lim',
      credits: 3,
      officer: '教务处',
      isExamScheduled: 'yes',
      gradeComposition: ['Continuous Assessment', 'Final Exam', 'Mid-term Exam'],
      roster: examMakeRoster('AXA26', ['周七', '吴八', '郑九', '冯十', '陈十一', '褚十二'])
    },
    {
      id: 'cls-dmt316',
      courseCode: 'DMT316',
      className: 'DMT316 3D Animation (01)',
      groupName: 'DMT316 3D Animation (01)', // 无课程组维度时以课程班代组
      instructor: 'Ms. Wong',
      credits: 3,
      officer: '教务处',
      // 故意把预留「是否排考」设为 yes，用来证明第一版仍按 Final Exam 排除
      isExamScheduled: 'yes',
      gradeComposition: ['Continuous Assessment', 'Continuous Assessment'],
      roster: examMakeRoster('DXA26', ['卫十三', '蒋十四', '沈十五'])
    },
    {
      id: 'cls-prj401',
      courseCode: 'PRJ401',
      className: 'PRJ401 Final Year Project (01)',
      groupName: 'PRJ401 Final Year Project (01)', // 无课程组维度时以课程班代组
      instructor: 'Dr. Ng',
      credits: 6,
      officer: '教务处',
      isExamScheduled: 'no',
      gradeComposition: ['Project'],
      roster: examMakeRoster('PXA26', ['韩十六', '杨十七'])
    }
  ];
}

function examBuildClassRow(src, batchId) {
  return {
    id: examClassRowId(src.id, batchId),
    sourceId: src.id,
    generated: false,
    batchId,
    courseCode: src.courseCode,
    className: src.className,
    groupId: src.groupId || '',
    groupName: src.groupName || src.className,
    instructor: src.instructor,
    credits: src.credits ?? '',
    officer: src.officer || '教务处',
    isExamScheduled: src.isExamScheduled,
    gradeComposition: [...(src.gradeComposition || [])],
    roster: (src.roster || []).map(s => ({ ...s })),
    durationMin: 120,
    paperMode: 'Closed Book',
    examDate: '',
    examTime: '',
    period: '',
    weekNo: '',
    classroomType: 'Lecture Hall',
    invigilateRequired: '需要',
    reviewStatus: '待安排',
    paperNo: '',
    roomId: '',
    mergeSplit: '独立班',
    invigilatorIds: [],
    seats: [],
    rosterChangedAfterRoom: false,
    roomRechecked: false,
    rosterUpdatedAt: '2026-12-20 10:00:00',
    arrangeUpdatedAt: ''
  };
}

function examAssignConsecutiveSeats(classIds, roomId) {
  // 大考场一座多班时座位号跨班连续，不按班从 1 重计
  let nextNo = 1;
  classIds.forEach(classId => {
    const row = examGetClass(classId);
    if (!row) return;
    const active = (row.roster || []).filter(s => !s.withdrawn);
    row.roomId = roomId;
    row.seats = active.map(stu => ({
      seatNo: nextNo++,
      studentNo: stu.studentNo,
      name: stu.name,
      vacant: false
    }));
  });
}

function ensureExamStore() {
  if (EXAM_STORE) return EXAM_STORE;
  const offeringSources = examTryOfferingSources();
  const sources = offeringSources.length >= 3 ? offeringSources : examFixtureSources();
  const currentBatchId = 'batch-202609';
  EXAM_STORE = {
    currentBatchId,
    batches: [
      {
        id: 'batch-202604',
        term: '2026/04',
        name: '2026/04 Final Exam',
        type: '期末考核',
        editDeadline: '2026-06-20 17:00',
        queryStart: '2026-06-01',
        queryEnd: '2026-06-30',
        published: true,
        locked: true
      },
      {
        id: currentBatchId,
        term: '2026/09',
        name: '2026/09 Final Exam',
        type: '期末考核',
        editDeadline: '2027-01-10 17:00',
        queryStart: '2026-12-01',
        queryEnd: '2027-01-31',
        published: true,
        locked: false
      }
    ],
    rooms: examCloneRooms(),
    invigilators: [
      { id: 'inv-1', staffNo: 'T1001', campusId: 'T1001', type: 'Use', visible: 'Y', name: 'Chen Teacher', originalName: 'Chen Teacher', chineseName: '陈老师', category: 'FACULTY', dept: '数学系', resigned: '否', email: 'chen@xmu.edu.my', leaveStatus: '在岗' },
      { id: 'inv-2', staffNo: 'T1002', campusId: 'T1002', type: 'Use', visible: 'Y', name: 'Lin Teacher', originalName: 'Lin Teacher', chineseName: '林老师', category: 'FACULTY', dept: '会计系', resigned: '否', email: 'lin@xmu.edu.my', leaveStatus: '在岗' },
      { id: 'inv-3', staffNo: 'T1003', campusId: 'T1003', type: 'Use', visible: 'Y', name: 'Huang Teacher', originalName: 'Huang Teacher', chineseName: '黄老师', category: 'ADMIN', dept: '教务处', resigned: '否', email: 'huang@xmu.edu.my', leaveStatus: '请假' },
      { id: 'inv-4', staffNo: 'A2001', campusId: 'A2001', type: 'NoUse', visible: 'N', name: 'Admin Lee', originalName: 'Admin Lee', chineseName: '李行政', category: 'ADMIN', dept: 'Registry', resigned: '否', email: 'lee@xmu.edu.my', leaveStatus: '在岗' }
    ],
    historyRows: [
      { scope: 'setting', time: '2026-12-01 09:10:00', actor: '教务处', text: '维护 2026/09 Final Exam 查询时间窗' },
      { scope: 'arrange', time: '2026-12-20 14:22:00', actor: '教务处', text: '生成含 Final Exam 的课程组' },
      { scope: 'status', time: '2026-12-26 11:03:00', actor: '教务处', text: '录入考试情况代码' }
    ],
    queryUploadNos: [],
    classSources: sources,
    classes: [],
    statusRows: []
  };
  // 弃用：进入考务即自动生成并预排前两班。原因：考试列表改为点「生成」后才出现
  // const generated = examGeneratedClasses(currentBatchId);
  // const first = generated[0];
  // const second = generated[1];
  // if (first) { ... 预填日期/考场/座位 ... }
  // 上一学期已发布批次保留排考信息，用来演示「有排考信息时不能取消发布」
  sources.forEach(src => {
    if (!examClassHasFinalExam(src)) return;
    const row = examBuildClassRow(src, 'batch-202604');
    row.generated = true;
    EXAM_STORE.classes.push(row);
  });
  examHydrateStore();
  return EXAM_STORE;
}

/** 补齐名单、监考人员、考试情况上的原系统字段，兼容刷新前的内存数据 */
function examHydrateStore() {
  (EXAM_STORE?.classSources || []).concat(EXAM_STORE?.classes || []).forEach(row => {
    (row.roster || []).forEach((stu, idx) => {
      if (!stu.programme) stu.programme = ['Mathematics', 'Finance', 'Software Engineering', 'Chemical Engineering'][idx % 4];
      if (!stu.intake) stu.intake = '202609';
      if (!stu.gender) stu.gender = idx % 2 ? 'Female' : 'Male';
      if (!stu.changeStatus) stu.changeStatus = '无';
    });
    if (row.roster && !row.rosterUpdatedAt) row.rosterUpdatedAt = '2026-12-20 10:00:00';
  });
  (EXAM_STORE?.invigilators || []).forEach(p => {
    if (!p.campusId) p.campusId = p.staffNo || '';
    if (!p.type) p.type = (p.visible === '隐藏' || p.visible === 'N') ? 'NoUse' : 'Use';
    if (!p.visible || p.visible === '可见' || p.visible === '隐藏') p.visible = p.visible === '隐藏' ? 'N' : (p.visible === '可见' ? 'Y' : (p.visible || 'Y'));
    if (!p.originalName) p.originalName = p.name || '';
    if (!p.chineseName) p.chineseName = p.name || '';
    if (!p.category) p.category = 'FACULTY';
    if (!p.resigned) p.resigned = '否';
    if (!p.email) p.email = `${String(p.staffNo || p.id).toLowerCase()}@xmu.edu.my`;
  });
  examHydrateStatusRows();
}

/** 生成后补考试情况演示行；没有已生成课程班时不造数 */
function examEnsureStatusRows() {
  if (!EXAM_STORE || EXAM_STORE.statusRows?.length) return;
  const generated = examGeneratedClasses(EXAM_STORE.currentBatchId);
  const statusClass = generated[0];
  if (!statusClass?.roster?.length) return;
  EXAM_STORE.statusRows = EXAM_STATUS_CODES.map((code, idx) => {
    const stu = statusClass.roster[idx % statusClass.roster.length];
    return {
      id: `st-${idx + 1}`,
      batchId: EXAM_STORE.currentBatchId,
      studentNo: stu.studentNo,
      studentName: stu.name,
      classId: statusClass.id,
      className: statusClass.className,
      groupName: examGroupLabel(statusClass),
      courseCode: statusClass.courseCode,
      officer: statusClass.officer,
      instructor: statusClass.instructor,
      intake: stu.intake || '202609',
      programme: stu.programme || 'Mathematics',
      changeStatus: stu.changeStatus || '无',
      statusCode: code,
      examDate: statusClass.examDate,
      recordedBy: '教务处',
      recordedAt: '2026-12-26 11:03:00'
    };
  });
}

/** 旧会话里的考试情况行补齐原系统字段，避免只剩学号姓名 */
function examHydrateStatusRows() {
  (EXAM_STORE?.statusRows || []).forEach(row => {
    const cls = examGetClass(row.classId) || examGeneratedClasses(row.batchId).find(c => c.courseCode === row.courseCode);
    const stu = examFindRosterStudent(cls, row.studentNo);
    if (!row.officer) row.officer = cls?.officer || '教务处';
    if (!row.instructor) row.instructor = cls?.instructor || '—';
    if (!row.intake) row.intake = stu?.intake || '202609';
    if (!row.programme) row.programme = stu?.programme || 'Mathematics';
    if (!row.changeStatus) row.changeStatus = stu?.changeStatus || '无';
    if (!row.recordedBy) row.recordedBy = '教务处';
    if (!row.recordedAt) row.recordedAt = '2026-12-26 11:03:00';
    if (!row.examDate) row.examDate = cls?.examDate || '';
  });
}

function examQueryVisible(batch) {
  if (!batch?.published) return false;
  const today = examToday();
  return today >= batch.queryStart && today <= batch.queryEnd;
}

function examFillBatchSelect(selectId) {
  const sel = document.getElementById(selectId);
  if (!sel) return;
  ensureExamStore();
  const cur = sel.value || EXAM_STORE.currentBatchId;
  sel.innerHTML = EXAM_STORE.batches.map(b =>
    `<option value="${examEsc(b.id)}">${examEsc(b.name)}</option>`
  ).join('');
  sel.value = EXAM_STORE.batches.some(b => b.id === cur) ? cur : EXAM_STORE.currentBatchId;
}

function examSelectedBatchId(selectId) {
  return document.getElementById(selectId)?.value || EXAM_STORE.currentBatchId;
}

function examMatchText(value, keyword) {
  if (!keyword) return true;
  return String(value || '').toLowerCase().includes(String(keyword).trim().toLowerCase());
}

function renderExamPage(pageId) {
  ensureExamStore();
  examHydrateStore();
  examEnsureStatusRows();
  syncExamLyChrome(pageId);
  if (pageId === 'exam-setting') renderExamSettingPage();
  if (pageId === 'exam-arrange') renderExamArrangePage();
  if (pageId === 'exam-room') renderExamRoomPage();
  if (pageId === 'exam-invigilate') renderExamInvigilatePage();
  if (pageId === 'exam-invigilator') renderExamInvigilatorPage();
  if (pageId === 'exam-seat') renderExamSeatPage();
  if (pageId === 'exam-hall') renderExamHallPage();
  if (pageId === 'exam-check') renderExamCheckPage();
  if (pageId === 'exam-query') renderExamQueryPage();
  if (pageId === 'exam-status') renderExamStatusPage();
}

function renderExamSettingPage() {
  examEnsureSortHeaders();
  const termKw = document.getElementById('exam-setting-filter-term')?.value || '';
  const pub = document.getElementById('exam-setting-filter-publish')?.value || '';
  const rows = examSortedRows('exam-setting', EXAM_STORE.batches.filter(b => {
    if (termKw && !examMatchText(b.term, termKw) && !examMatchText(b.name, termKw)) return false;
    if (pub === 'yes' && !b.published) return false;
    if (pub === 'no' && b.published) return false;
    return true;
  }), {
    '考试名称': b => b.name || '',
    '学期': b => b.term || '',
    '类型': b => b.type || '',
    '教务员编辑截止时间': b => b.editDeadline || '',
    '学生、教师查询时间点': b => b.queryStart || '',
    '发布': b => b.published ? '已发布' : '未发布',
    '锁定': b => b.locked ? '已锁定' : '未锁定'
  });
  const body = document.getElementById('exam-setting-body');
  if (!body) return;
  const paged = examPaginateRows('exam-setting', rows);
  body.innerHTML = paged.items.map(b => `
    <tr>
      <td>${examEsc(b.name)}</td>
      <td>${examEsc(b.term)}</td>
      <td>${examEsc(b.type)}</td>
      <td>${examEsc(b.editDeadline)}</td>
      <td>${examEsc(b.queryStart)} ~ ${examEsc(b.queryEnd)}</td>
      <td>${examTag(b.published ? '已发布' : '未发布', b.published ? 'success' : 'muted')}</td>
      <td>${examTag(b.locked ? '已锁定' : '未锁定', b.locked ? 'warning' : 'muted')}</td>
      ${examOps([
        { label: b.published ? '取消发布' : '发布', onclick: `toggleExamBatchPublish('${b.id}')` },
        { label: b.locked ? '解锁' : '锁定', onclick: `toggleExamBatchLock('${b.id}')` },
        { label: '修改', onclick: `openExamBatchModal('${b.id}')` }
      ])}
    </tr>
  `).join('') || '<tr><td colspan="8">暂无批次</td></tr>';
  examSetPager('exam-setting-pager', 'exam-setting', paged);
}

function queryExamSettingPage() {
  examResetPager('exam-setting');
  renderExamSettingPage();
}
function resetExamSettingQuery() {
  const term = document.getElementById('exam-setting-filter-term');
  const pub = document.getElementById('exam-setting-filter-publish');
  if (term) term.value = '';
  if (pub) pub.value = '';
  examResetPager('exam-setting');
  renderExamSettingPage();
}

function toggleExamBatchPublish(batchId) {
  const batch = examGetBatch(batchId);
  if (!batch) return;
  // 弃用：发布状态直接开关。原因：已发布批次须先移出全部排考信息才能取消发布
  // batch.published = !batch.published;
  if (batch.published) {
    if (examBatchHasArrangeInfo(batchId)) {
      alert('该批次已发布，需先移出全部排考信息后才能取消发布。');
      return;
    }
    batch.published = false;
  } else {
    batch.published = true;
  }
  examPushHistory('setting', `${batch.published ? '发布' : '取消发布'} ${batch.name}`);
  renderExamSettingPage();
}

function toggleExamBatchLock(batchId) {
  const batch = examGetBatch(batchId);
  if (!batch) return;
  batch.locked = !batch.locked;
  examPushHistory('setting', `${batch.locked ? '锁定' : '解锁'} ${batch.name}`);
  renderExamSettingPage();
}

function openExamBatchModal(batchId) {
  const batch = examGetBatch(batchId);
  if (!batch) return;
  document.getElementById('exam-batch-edit-id').value = batch.id;
  document.getElementById('exam-batch-edit-deadline').value = batch.editDeadline;
  document.getElementById('exam-batch-edit-query-start').value = batch.queryStart;
  document.getElementById('exam-batch-edit-query-end').value = batch.queryEnd;
  openExamDrawer('modal-exam-batch');
}

function saveExamBatchModal() {
  const batch = examGetBatch(document.getElementById('exam-batch-edit-id')?.value);
  if (!batch) return;
  batch.editDeadline = document.getElementById('exam-batch-edit-deadline')?.value || batch.editDeadline;
  batch.queryStart = document.getElementById('exam-batch-edit-query-start')?.value || batch.queryStart;
  batch.queryEnd = document.getElementById('exam-batch-edit-query-end')?.value || batch.queryEnd;
  examPushHistory('setting', `修改 ${batch.name} 的编辑截止与查询时间`);
  closeExamDrawer('modal-exam-batch');
  renderExamSettingPage();
}

function examArrangeFilteredRows() {
  const batchId = examSelectedBatchId('exam-arrange-filter-batch');
  // 弃用：只按课程号 / 课程班 / 状态筛选。原因：考试页筛选栏对齐原系统，并保留课程组
  // const code = document.getElementById('exam-arrange-filter-code')?.value || '';
  // const name = document.getElementById('exam-arrange-filter-name')?.value || '';
  // const status = document.getElementById('exam-arrange-filter-status')?.value || '';
  const filters = examClassFilterIds('exam-arrange');
  return examGeneratedClasses(batchId).filter(row => examMatchClassFilters(row, filters));
}

function renderExamArrangePage() {
  examFillBatchSelect('exam-arrange-filter-batch');
  examFillClassFilterOptions('exam-arrange', examSelectedBatchId('exam-arrange-filter-batch'));
  examEnsureSortHeaders();
  const body = document.getElementById('exam-arrange-body');
  if (!body) return;
  const rows = examSortedRows('exam-arrange', examArrangeFilteredRows(), examClassSortGetters());
  const paged = examPaginateRows('exam-arrange', rows);
  body.innerHTML = paged.items.map(row => `
    <tr>
      <td class="ly-col-check"><input type="checkbox" data-exam-id="${examEsc(row.id)}" aria-label="选择 ${examEsc(row.courseCode)}" ${examArrangeSelectedIds.has(row.id) ? 'checked' : ''} onchange="toggleExamArrangeCheck('${row.id}', this.checked)"></td>
      <td>${examEsc(row.officer)}</td>
      <td>${examEsc(row.courseCode)}</td>
      <td>${examEsc(row.className)}</td>
      <td>${examEsc(examGroupLabel(row))}</td>
      <td>${examInstructorHtml(row.instructor)}</td>
      <td>${examEnrolledCount(row)}</td>
      <td>${examEsc(row.durationMin)} 分钟</td>
      <td>${examEsc(row.paperMode)}</td>
      <td>${examEsc(row.examDate || '—')}</td>
      <td>${examEsc(row.weekNo || '—')}</td>
      <td>${examEsc(examWeekdayLabel(row.examDate))}</td>
      <td>${examEsc(row.examTime || '—')}</td>
      <td>${examEsc(row.period || '—')}</td>
      <td>${examEsc(row.classroomType || '—')}</td>
      <td>${examEsc(row.invigilateRequired)}</td>
      <td>${examTag(row.reviewStatus, row.reviewStatus === '已安排' ? 'success' : 'warning')}</td>
      <td>${examEsc(row.paperNo || '—')}</td>
      ${examOps([
        { label: '安排', onclick: `openExamArrangeModal('${row.id}')` },
        { label: '删除', danger: true, onclick: `deleteExamArrangeRow('${row.id}')` }
      ])}
    </tr>
  `).join('') || '<tr><td colspan="19">当前批次还没有生成考试。请点「生成」，选择含 Final Exam 的课程组。</td></tr>';
  examSetPager('exam-arrange-pager', 'exam-arrange', paged);
  examSyncArrangeCheckAll(paged.items);
}

/** 勾选当前页某一行，供导出使用 */
function toggleExamArrangeCheck(classId, checked) {
  if (checked) examArrangeSelectedIds.add(classId);
  else examArrangeSelectedIds.delete(classId);
  examSyncArrangeCheckAll();
}

/** 全选 / 取消当前页考试行 */
function toggleExamArrangeCheckAll(checked) {
  document.querySelectorAll('#exam-arrange-body input[type="checkbox"]').forEach(el => {
    el.checked = checked;
    const classId = el.dataset.examId;
    if (!classId) return;
    if (checked) examArrangeSelectedIds.add(classId);
    else examArrangeSelectedIds.delete(classId);
  });
  examSyncArrangeCheckAll();
}

/** 按当前页勾选情况回写表头全选框 */
function examSyncArrangeCheckAll(pageItems) {
  const all = document.getElementById('exam-arrange-check-all');
  if (!all) return;
  const boxes = [...document.querySelectorAll('#exam-arrange-body input[type="checkbox"]')];
  all.checked = boxes.length > 0 && boxes.every(el => el.checked);
  all.indeterminate = boxes.some(el => el.checked) && !all.checked;
}

function examArrangeCandidates(batchId) {
  ensureExamStore();
  const generatedIds = new Set(
    (EXAM_STORE.classes || [])
      .filter(c => c.batchId === batchId && c.generated)
      .map(c => c.sourceId)
  );
  return (EXAM_STORE.classSources || []).filter(src => examClassHasFinalExam(src) && !generatedIds.has(src.id));
}

/** 生成候选按课程号 / 课程班 / 课程组 / 任课教师筛选，口径对齐考试主列表查询 */
function examGenerateFilteredRows() {
  const code = document.getElementById('exam-generate-filter-code')?.value || '';
  const name = document.getElementById('exam-generate-filter-name')?.value || '';
  const group = document.getElementById('exam-generate-filter-group')?.value || '';
  const teacher = document.getElementById('exam-generate-filter-teacher')?.value || '';
  return examArrangeCandidates(examGenerateBatchId).filter(src => {
    if (!examMatchText(src.courseCode, code)) return false;
    if (!examMatchText(src.className, name)) return false;
    if (!examMatchText(examGroupLabel(src), group)) return false;
    if (!examMatchText(src.instructor, teacher) && !examInstructorNames(src.instructor).some(n => examMatchText(n, teacher))) return false;
    return true;
  });
}

/** 生成列表表头全选：只对照当前筛选结果 */
function examSyncGenerateCheckAll() {
  const all = document.getElementById('exam-generate-check-all');
  if (!all) return;
  const rows = examGenerateFilteredRows();
  const selectedCount = rows.filter(src => examGenerateSelectedIds.has(src.id)).length;
  all.checked = rows.length > 0 && selectedCount === rows.length;
  all.indeterminate = selectedCount > 0 && selectedCount < rows.length;
  all.disabled = rows.length === 0;
  const countEl = document.getElementById('exam-generate-count');
  if (countEl) countEl.textContent = `共 ${rows.length} 条，已选 ${selectedCount} 条`;
}

/** 把当前批次可生成课程班画成与主列表同类的表格 */
function renderExamGeneratePicker() {
  const body = document.getElementById('exam-generate-body');
  if (!body) return;
  examEnsureSortHeaders();
  const rows = examSortedRows('exam-generate', examGenerateFilteredRows(), examClassSortGetters());
  body.innerHTML = rows.map(src => `
    <tr>
      <td class="ly-col-check"><input type="checkbox" data-source-id="${examEsc(src.id)}" aria-label="选择 ${examEsc(src.courseCode)}" ${examGenerateSelectedIds.has(src.id) ? 'checked' : ''} onchange="toggleExamGenerateCheck('${src.id}', this.checked)"></td>
      <td>${examEsc(src.officer || '教务处')}</td>
      <td>${examEsc(src.courseCode)}</td>
      <td>${examEsc(src.className)}</td>
      <td>${examEsc(examGroupLabel(src))}</td>
      <td>${examInstructorHtml(src.instructor)}</td>
      <td>${examEnrolledCount(src)}</td>
      <td>120 分钟</td>
      <td>Closed Book</td>
    </tr>
  `).join('') || '<tr><td colspan="9">当前批次没有可生成的课程组。</td></tr>';
  examSyncGenerateCheckAll();
}

/** 打开生成抽屉：列出当前批次尚未生成、且含 Final Exam 的课程班 */
function openExamGenerateDrawer() {
  const batchId = examSelectedBatchId('exam-arrange-filter-batch');
  const batch = examGetBatch(batchId);
  if (batch?.locked) {
    alert('当前批次已锁定，不能生成考试。');
    return;
  }
  examGenerateBatchId = batchId;
  examGenerateSelectedIds.clear();
  ['exam-generate-filter-code', 'exam-generate-filter-name', 'exam-generate-filter-group', 'exam-generate-filter-teacher'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = '';
  });
  const hint = document.getElementById('exam-generate-hint');
  const rows = examArrangeCandidates(batchId);
  // 打开时默认勾选全部候选，方便一次生成；用户再取消不需要的课程组
  rows.forEach(src => examGenerateSelectedIds.add(src.id));
  if (hint) {
    hint.textContent = `当前批次：${batch?.name || '—'}。请选择要生成的课程组，仅成绩构成含 Final Exam 的课程进入排考。无课程组维度时以课程班代组。`;
  }
  renderExamGeneratePicker();
  openExamDrawer('modal-exam-generate');
}

/** 生成抽屉点查询：按当前条件重绘候选表 */
function queryExamGeneratePicker() {
  renderExamGeneratePicker();
}

/** 生成抽屉重置筛选，保留已勾选课程班 */
function resetExamGenerateQuery() {
  ['exam-generate-filter-code', 'exam-generate-filter-name', 'exam-generate-filter-group', 'exam-generate-filter-teacher'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = '';
  });
  renderExamGeneratePicker();
}

/** 勾选生成候选某一行 */
function toggleExamGenerateCheck(sourceId, checked) {
  if (checked) examGenerateSelectedIds.add(sourceId);
  else examGenerateSelectedIds.delete(sourceId);
  examSyncGenerateCheckAll();
}

/** 生成抽屉全选：作用于当前筛选结果，未显示的已选项保持原勾选 */
function toggleExamGenerateCheckAll(checked) {
  examGenerateFilteredRows().forEach(src => {
    if (checked) examGenerateSelectedIds.add(src.id);
    else examGenerateSelectedIds.delete(src.id);
  });
  renderExamGeneratePicker();
}

/* 弃用：卡片列表按 DOM 勾选。原因：生成候选改为表格 + 跨筛选保留勾选
function toggleExamGenerateCheckAll(checked) {
  document.querySelectorAll('#exam-generate-list input[type="checkbox"]').forEach(el => {
    el.checked = checked;
  });
}
*/

/** 把勾选的课程班生成到当前批次考试列表 */
function confirmExamGenerate() {
  const batchId = examGenerateBatchId || examSelectedBatchId('exam-arrange-filter-batch');
  const batch = examGetBatch(batchId);
  if (batch?.locked) {
    alert('当前批次已锁定，不能生成考试。');
    return;
  }
  const selected = examArrangeCandidates(batchId)
    .map(src => src.id)
    .filter(sourceId => examGenerateSelectedIds.has(sourceId));
  if (!selected.length) {
    alert('请选择要生成的课程组。');
    return;
  }
  selected.forEach(sourceId => {
    const src = (EXAM_STORE.classSources || []).find(item => item.id === sourceId);
    if (!src || !examClassHasFinalExam(src)) return;
    if ((EXAM_STORE.classes || []).some(c => c.batchId === batchId && c.sourceId === sourceId && c.generated)) return;
    const row = examBuildClassRow(src, batchId);
    row.generated = true;
    EXAM_STORE.classes.push(row);
  });
  examEnsureStatusRows();
  examPushHistory('arrange', `生成 ${selected.length} 条含 Final Exam 的课程组`);
  closeExamDrawer('modal-exam-generate');
  examResetPager('exam-arrange');
  renderExamArrangePage();
}

/** 导出考试列表：有勾选导出勾选行，否则导出当前查询结果 */
function exportExamArrangePage() {
  const filtered = examSortedRows('exam-arrange', examArrangeFilteredRows(), examClassSortGetters());
  const selected = filtered.filter(row => examArrangeSelectedIds.has(row.id));
  const rows = selected.length ? selected : filtered;
  if (!rows.length) {
    alert('没有可导出的考试记录。');
    return;
  }
  const headers = ['负责人', '课程代码', '课程班名称', '课程组', '任课教师', '修课人数', '考试时长', '考核方式', '考试日期', '周数', '星期', '考试时间', '节次', '教室类型', '监考要求', '状态', '试卷编号'];
  const lines = [headers.join(',')].concat(rows.map(row => [
    row.officer,
    row.courseCode,
    row.className,
    examGroupLabel(row),
    examInstructorNames(row.instructor).join(' / '),
    examEnrolledCount(row),
    `${row.durationMin} 分钟`,
    row.paperMode,
    row.examDate || '',
    row.weekNo || '',
    examWeekdayLabel(row.examDate) === '—' ? '' : examWeekdayLabel(row.examDate),
    row.examTime || '',
    row.period || '',
    row.classroomType || '',
    row.invigilateRequired || '',
    row.reviewStatus || '',
    row.paperNo || ''
  ].map(examCsvCell).join(',')));
  const blob = new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  const batch = examGetBatch(examSelectedBatchId('exam-arrange-filter-batch'));
  a.href = URL.createObjectURL(blob);
  a.download = `考试安排-${batch?.name || 'export'}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** CSV 单元格转义：含逗号或换行时加引号 */
function examCsvCell(value) {
  const text = String(value ?? '');
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function queryExamArrangePage() {
  examArrangeSelectedIds.clear();
  examResetPager('exam-arrange');
  renderExamArrangePage();
}
function resetExamArrangeQuery() {
  examClearFilterIds([
    'exam-arrange-filter-officer', 'exam-arrange-filter-date', 'exam-arrange-filter-slot',
    'exam-arrange-filter-code', 'exam-arrange-filter-group', 'exam-arrange-filter-teacher',
    'exam-arrange-filter-mode', 'exam-arrange-filter-status', 'exam-arrange-filter-paper',
    'exam-arrange-filter-kw'
  ]);
  examArrangeSelectedIds.clear();
  examResetPager('exam-arrange');
  renderExamArrangePage();
}

/** 删除已生成考试行：去掉排考记录后，该课程组可再次出现在生成列表 */
function deleteExamArrangeRow(classId) {
  const row = examGetClass(classId);
  const batch = examGetBatch(row?.batchId);
  if (!row) return;
  if (batch?.locked) {
    alert('当前批次已锁定，不能删除考试。');
    return;
  }
  const groupLabel = examGroupLabel(row);
  if (!confirm(`确定删除 ${row.courseCode} ${row.className} / ${groupLabel} 的考试？删除后可重新生成。`)) return;
  EXAM_STORE.classes = (EXAM_STORE.classes || []).filter(item => item.id !== classId);
  examArrangeSelectedIds.delete(classId);
  // 考试情况演示行若挂在被删课程组上，一并去掉，避免留下无主记录
  EXAM_STORE.statusRows = (EXAM_STORE.statusRows || []).filter(item => {
    if (item.classId) return item.classId !== classId;
    return !(item.courseCode === row.courseCode && item.className === row.className && (item.groupName || item.className) === groupLabel);
  });
  if (!examGeneratedClasses(row.batchId).length) EXAM_STORE.statusRows = [];
  renderExamArrangePage();
}

function openExamArrangeModal(classId) {
  const row = examGetClass(classId);
  const batch = examGetBatch(row?.batchId);
  if (!row) return;
  if (batch?.locked) {
    alert('当前批次已锁定，不能修改排考安排。');
    return;
  }
  examEditingClassId = classId;
  document.getElementById('exam-arrange-duration').value = row.durationMin || 120;
  document.getElementById('exam-arrange-mode').value = row.paperMode || 'Closed Book';
  document.getElementById('exam-arrange-date').value = row.examDate || '';
  document.getElementById('exam-arrange-time').value = row.examTime || '';
  document.getElementById('exam-arrange-period').value = row.period || '';
  document.getElementById('exam-arrange-week').value = row.weekNo || '';
  document.getElementById('exam-arrange-room-type').value = row.classroomType || 'Lecture Hall';
  document.getElementById('exam-arrange-invigilate').value = row.invigilateRequired || '需要';
  document.getElementById('exam-arrange-paper').value = row.paperNo || '';
  openExamDrawer('modal-exam-arrange');
}

function saveExamArrangeModal() {
  const row = examGetClass(examEditingClassId);
  if (!row) return;
  row.durationMin = Number(document.getElementById('exam-arrange-duration')?.value || 120);
  row.paperMode = document.getElementById('exam-arrange-mode')?.value || 'Closed Book';
  row.examDate = document.getElementById('exam-arrange-date')?.value || '';
  row.examTime = document.getElementById('exam-arrange-time')?.value || '';
  row.period = document.getElementById('exam-arrange-period')?.value || '';
  row.weekNo = document.getElementById('exam-arrange-week')?.value || '';
  row.classroomType = document.getElementById('exam-arrange-room-type')?.value || '';
  row.invigilateRequired = document.getElementById('exam-arrange-invigilate')?.value || '需要';
  row.paperNo = document.getElementById('exam-arrange-paper')?.value || '';
  row.reviewStatus = row.examDate && row.examTime ? '已安排' : '待安排';
  row.arrangeUpdatedAt = `${examToday()} 15:00:00`;
  examPushHistory('arrange', `安排 ${row.courseCode} ${examGroupLabel(row)} 考试时间`);
  closeExamDrawer('modal-exam-arrange');
  renderExamArrangePage();
}

function renderExamRoomPage() {
  examFillBatchSelect('exam-room-filter-batch');
  const batchId = examSelectedBatchId('exam-room-filter-batch');
  examFillClassFilterOptions('exam-room', batchId);
  examEnsureSortHeaders();
  const assigned = examFilterValue('exam-room-filter-assigned');
  const filters = examClassFilterIds('exam-room');
  const body = document.getElementById('exam-room-body');
  if (!body) return;
  const rows = examSortedRows('exam-room', examGeneratedClasses(batchId).filter(row => {
    if (!examMatchClassFilters(row, filters)) return false;
    if (assigned === 'yes' && !row.roomId) return false;
    if (assigned === 'no' && row.roomId) return false;
    return true;
  }), examClassSortGetters());
  const paged = examPaginateRows('exam-room', rows);
  body.innerHTML = paged.items.map((row, idx) => {
    const room = examGetRoom(row.roomId);
    return `<tr>
      <td>${examEsc(examDisplayId(row, idx))}</td>
      <td>${examEsc(row.officer)}</td>
      <td>${examEsc(row.courseCode)}</td>
      <td>${examEsc(row.className)}</td>
      <td>${examEsc(examGroupLabel(row))}</td>
      <td>${examEsc(row.credits ?? '—')}</td>
      <td>${examInstructorHtml(row.instructor)}</td>
      <td>${examEnrolledCount(row)}</td>
      <td>${examEsc(row.paperMode || '—')}</td>
      <td>${examEsc(row.examDate || '—')}</td>
      <td>${examEsc(row.weekNo || '—')}</td>
      <td>${examEsc(examWeekdayLabel(row.examDate))}</td>
      <td>${examEsc(row.examTime || '—')}</td>
      <td>${examEsc(row.period || '—')}</td>
      <td>${examEsc(row.classroomType || '—')}</td>
      <td>${examEsc(row.invigilateRequired || '—')}</td>
      <td>${examTag(row.reviewStatus, row.reviewStatus === '已安排' ? 'success' : 'warning')}</td>
      <td>${room ? examEsc(room.name) : '—'}</td>
      <td>${examEsc(examMergeSplitLabel(row))}</td>
      ${examOps([{ label: '排考场', onclick: `openExamRoomModal('${row.id}')` }])}
    </tr>`;
  }).join('') || '<tr><td colspan="20">暂无排考课程组</td></tr>';
  examSetPager('exam-room-pager', 'exam-room', paged);
}

function queryExamRoomPage() {
  examResetPager('exam-room');
  renderExamRoomPage();
}
function resetExamRoomQuery() {
  examClearFilterIds([
    'exam-room-filter-officer', 'exam-room-filter-date', 'exam-room-filter-slot',
    'exam-room-filter-code', 'exam-room-filter-group', 'exam-room-filter-teacher',
    'exam-room-filter-mode', 'exam-room-filter-status', 'exam-room-filter-merge',
    'exam-room-filter-week', 'exam-room-filter-weekday', 'exam-room-filter-room-type',
    'exam-room-filter-assigned'
  ]);
  examResetPager('exam-room');
  renderExamRoomPage();
}

function openExamRoomModal(classId) {
  const row = examGetClass(classId);
  const batch = examGetBatch(row?.batchId);
  if (!row) return;
  if (batch?.locked) {
    alert('当前批次已锁定，不能修改考场。');
    return;
  }
  examAssigningClassId = classId;
  const sel = document.getElementById('exam-room-assign-select');
  const need = examEnrolledCount(row);
  sel.innerHTML = EXAM_STORE.rooms.map(room => {
    const enough = room.examSeats >= need ? '' : '（考试座位不足）';
    return `<option value="${examEsc(room.id)}">${examEsc(room.name)} · 考试座位 ${room.examSeats} / 上课座位 ${room.capacity}${enough}</option>`;
  }).join('');
  sel.value = row.roomId || EXAM_STORE.rooms[0]?.id || '';
  document.getElementById('exam-room-assign-hint').textContent =
    `本班在籍 ${need} 人。考场容量按考试座位数计算，不按上课座位数。`;
  openExamDrawer('modal-exam-room');
}

function saveExamRoomModal() {
  const row = examGetClass(examAssigningClassId);
  const roomId = document.getElementById('exam-room-assign-select')?.value;
  const room = examGetRoom(roomId);
  if (!row || !room) return;
  const need = examEnrolledCount(row);
  if (room.examSeats < need) {
    alert(`考试座位 ${room.examSeats} 少于在籍人数 ${need}，请改选更大考场或大考场。`);
    return;
  }
  const sameSlot = examGeneratedClasses(row.batchId).filter(c =>
    c.id !== row.id && c.roomId === roomId && c.examDate === row.examDate && c.examTime === row.examTime
  );
  const classIds = [...sameSlot.map(c => c.id), row.id];
  const total = classIds.reduce((sum, id) => sum + examEnrolledCount(examGetClass(id)), 0);
  if (total > room.examSeats) {
    alert(`该时段已排考生 ${total} 人，超过考试座位 ${room.examSeats}。`);
    return;
  }
  examAssignConsecutiveSeats(classIds, roomId);
  classIds.forEach(id => {
    const item = examGetClass(id);
    if (!item) return;
    item.mergeSplit = classIds.length > 1 ? '合班' : '独立班';
    item.rosterChangedAfterRoom = false;
    item.roomRechecked = true;
  });
  closeExamDrawer('modal-exam-room');
  renderExamRoomPage();
}

function renderExamInvigilatorPage() {
  examEnsureSortHeaders();
  examFillSelectOptions('exam-invigilator-filter-dept', EXAM_STORE.invigilators.map(p => p.dept));
  const type = examFilterValue('exam-invigilator-filter-type');
  const dept = examFilterValue('exam-invigilator-filter-dept');
  const kw = examFilterValue('exam-invigilator-filter-kw');
  const body = document.getElementById('exam-invigilator-body');
  if (!body) return;
  const rows = examSortedRows('exam-invigilator', EXAM_STORE.invigilators.filter(p => {
    if (type && p.type !== type) return false;
    if (dept && p.dept !== dept) return false;
    if (kw && !examMatchText(p.name, kw) && !examMatchText(p.chineseName, kw) && !examMatchText(p.campusId, kw) && !examMatchText(p.staffNo, kw)) return false;
    return true;
  }), {
    'ID': p => p.staffNo || p.id || '',
    'campusID': p => p.campusId || '',
    '类型': p => p.type || '',
    '是否显示': p => p.visible || '',
    '姓名': p => p.name || '',
    '原记录姓名': p => p.originalName || '',
    '中文姓名': p => p.chineseName || '',
    '类别': p => p.category || '',
    '部门': p => p.dept || '',
    '离职': p => p.resigned || '',
    'Email': p => p.email || ''
  });
  const paged = examPaginateRows('exam-invigilator', rows);
  body.innerHTML = paged.items.map(p => `
    <tr>
      <td>${examEsc(p.staffNo || p.id)}</td>
      <td>${examEsc(p.campusId || '—')}</td>
      <td>${examEsc(p.type || '—')}</td>
      <td>${examEsc(p.visible || '—')}</td>
      <td>${examEsc(p.name || '—')}</td>
      <td>${examEsc(p.originalName || '—')}</td>
      <td>${examEsc(p.chineseName || '—')}</td>
      <td>${examEsc(p.category || '—')}</td>
      <td>${examEsc(p.dept || '—')}</td>
      <td>${examEsc(p.resigned || '否')}</td>
      <td>${examEsc(p.email || '—')}</td>
    </tr>
  `).join('') || '<tr><td colspan="11">暂无监考人员</td></tr>';
  examSetPager('exam-invigilator-pager', 'exam-invigilator', paged);
}

function queryExamInvigilatorPage() {
  examResetPager('exam-invigilator');
  renderExamInvigilatorPage();
}
function resetExamInvigilatorQuery() {
  examClearFilterIds(['exam-invigilator-filter-type', 'exam-invigilator-filter-dept', 'exam-invigilator-filter-kw']);
  examResetPager('exam-invigilator');
  renderExamInvigilatorPage();
}

function examInvigilatorNames(ids) {
  return (ids || []).map(id => EXAM_STORE.invigilators.find(p => p.id === id)?.name).filter(Boolean).join('、') || '—';
}

function renderExamInvigilatePage() {
  examFillBatchSelect('exam-invigilate-filter-batch');
  const batchId = examSelectedBatchId('exam-invigilate-filter-batch');
  examFillClassFilterOptions('exam-invigilate', batchId);
  examEnsureSortHeaders();
  const filters = examClassFilterIds('exam-invigilate');
  const body = document.getElementById('exam-invigilate-body');
  if (!body) return;
  const rows = examSortedRows('exam-invigilate', examGeneratedClasses(batchId).filter(row => examMatchClassFilters(row, filters)), examClassSortGetters());
  const paged = examPaginateRows('exam-invigilate', rows);
  body.innerHTML = paged.items.map((row, idx) => {
    const room = examGetRoom(row.roomId);
    return `<tr>
      <td>${examEsc(examDisplayId(row, idx))}</td>
      <td>${examEsc(row.officer)}</td>
      <td>${examEsc(row.courseCode)}</td>
      <td>${examEsc(row.className)}</td>
      <td>${examEsc(examGroupLabel(row))}</td>
      <td>${examInstructorHtml(row.instructor)}</td>
      <td>${examEnrolledCount(row)}</td>
      <td>${examEsc(row.paperMode || '—')}</td>
      <td>${examEsc(row.examDate || '—')}</td>
      <td>${examEsc(row.weekNo || '—')}</td>
      <td>${examEsc(examWeekdayLabel(row.examDate))}</td>
      <td>${examEsc(row.examTime || '—')}</td>
      <td>${examEsc(row.classroomType || '—')}</td>
      <td>${examEsc(row.invigilateRequired || '—')}</td>
      <td>${room ? examEsc(room.name) : '—'}</td>
      <td>${examEsc(examMergeSplitLabel(row))}</td>
      <td>${examEsc(examInvigilatorNames(row.invigilatorIds))}</td>
      ${examOps([{ label: '安排监考', onclick: `openExamInvigilateModal('${row.id}')` }])}
    </tr>`;
  }).join('') || '<tr><td colspan="18">暂无排考课程组</td></tr>';
  examSetPager('exam-invigilate-pager', 'exam-invigilate', paged);
}

function queryExamInvigilatePage() {
  examResetPager('exam-invigilate');
  renderExamInvigilatePage();
}
function resetExamInvigilateQuery() {
  examClearFilterIds([
    'exam-invigilate-filter-officer', 'exam-invigilate-filter-date', 'exam-invigilate-filter-slot',
    'exam-invigilate-filter-code', 'exam-invigilate-filter-group', 'exam-invigilate-filter-teacher',
    'exam-invigilate-filter-mode', 'exam-invigilate-filter-merge'
  ]);
  examResetPager('exam-invigilate');
  renderExamInvigilatePage();
}

function examInvigilateOptionHtml(includeEmpty) {
  const options = EXAM_STORE.invigilators
    .filter(p => p.leaveStatus !== '请假' && p.type !== 'NoUse')
    .map(p => `<option value="${examEsc(p.id)}">${examEsc(p.campusId || p.staffNo)} ${examEsc(p.chineseName || p.name)} · ${examEsc(p.dept)}</option>`)
    .join('');
  return (includeEmpty ? '<option value="">不安排</option>' : '') + options;
}

function openExamInvigilateModal(classId) {
  const row = examGetClass(classId);
  if (!row) return;
  examInvigilateClassId = classId;
  const sel = document.getElementById('exam-invigilate-select');
  const sel2 = document.getElementById('exam-invigilate-select-2');
  const sel3 = document.getElementById('exam-invigilate-select-3');
  sel.innerHTML = examInvigilateOptionHtml(false);
  if (sel2) sel2.innerHTML = examInvigilateOptionHtml(true);
  if (sel3) sel3.innerHTML = examInvigilateOptionHtml(true);
  sel.value = row.invigilatorIds?.[0] || sel.options[0]?.value || '';
  if (sel2) sel2.value = row.invigilatorIds?.[1] || '';
  if (sel3) sel3.value = row.invigilatorIds?.[2] || '';
  openExamDrawer('modal-exam-invigilate');
}

function saveExamInvigilateModal() {
  const row = examGetClass(examInvigilateClassId);
  const ids = [
    document.getElementById('exam-invigilate-select')?.value,
    document.getElementById('exam-invigilate-select-2')?.value,
    document.getElementById('exam-invigilate-select-3')?.value
  ].filter(Boolean);
  const unique = [...new Set(ids)];
  if (!row || !unique.length) return;
  row.invigilatorIds = unique.slice(0, 3);
  closeExamDrawer('modal-exam-invigilate');
  renderExamInvigilatePage();
}

function examSeatGroups(batchId) {
  const map = new Map();
  examGeneratedClasses(batchId).forEach(row => {
    if (!row.roomId || !row.examDate || !row.examTime) return;
    const key = `${row.examDate}|${row.examTime}|${row.roomId}`;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(row);
  });
  return [...map.entries()].map(([key, classes]) => {
    const room = examGetRoom(classes[0].roomId);
    const candidateCount = classes.reduce((sum, c) => sum + (c.seats || []).filter(s => !s.vacant).length, 0);
    return { key, classes, room, candidateCount };
  });
}

function examSeatClassRows(batchId) {
  return examGeneratedClasses(batchId).filter(row => row.roomId && row.examDate && row.examTime);
}

function renderExamSeatPage() {
  examFillBatchSelect('exam-seat-filter-batch');
  const batchId = examSelectedBatchId('exam-seat-filter-batch');
  examFillClassFilterOptions('exam-seat', batchId);
  const rooms = examSeatClassRows(batchId).map(row => examGetRoom(row.roomId)).filter(Boolean);
  examFillSelectOptions('exam-seat-filter-building', rooms.map(examRoomBuilding));
  examEnsureSortHeaders();
  const officer = examFilterValue('exam-seat-filter-officer');
  const building = examFilterValue('exam-seat-filter-building');
  const date = examFilterValue('exam-seat-filter-date');
  const course = examFilterValue('exam-seat-filter-course');
  const group = examFilterValue('exam-seat-filter-group');
  const diff = examFilterValue('exam-seat-filter-diff');
  const roomKw = examFilterValue('exam-seat-filter-room');
  const body = document.getElementById('exam-seat-body');
  if (!body) return;
  const rows = examSortedRows('exam-seat', examSeatClassRows(batchId).filter(row => {
    const room = examGetRoom(row.roomId);
    const enrolled = examEnrolledCount(row);
    const seats = room?.examSeats ?? 0;
    if (officer && row.officer !== officer) return false;
    if (building && examRoomBuilding(room) !== building) return false;
    if (date && row.examDate !== date) return false;
    if (course && !examMatchText(row.courseCode, course) && !examMatchText(row.className, course)) return false;
    if (group && !examMatchText(examGroupLabel(row), group)) return false;
    if (diff === 'enough' && seats < enrolled) return false;
    if (diff === 'short' && seats >= enrolled) return false;
    if (roomKw && !examMatchText(room?.name, roomKw)) return false;
    return true;
  }), {
    '序号': row => examDisplayId(row),
    '负责人': row => row.officer || '',
    '考试日期': row => row.examDate || '',
    '考试时间': row => row.examTime || '',
    '教室': row => examGetRoom(row.roomId)?.name || '',
    '考位数': row => examGetRoom(row.roomId)?.examSeats ?? '',
    '考试课程班': row => row.className || '',
    '课程组': row => examGroupLabel(row),
    '考生数': row => examEnrolledCount(row),
    '任课教师': row => examInstructorNames(row.instructor).join(' '),
    '教师类型': () => '专任教师',
    '监考一': row => examInvigilatorNameAt(row.invigilatorIds, 0),
    '监考二': row => examInvigilatorNameAt(row.invigilatorIds, 1),
    '监考三': row => examInvigilatorNameAt(row.invigilatorIds, 2),
    '试卷号': row => row.paperNo || ''
  });
  const paged = examPaginateRows('exam-seat', rows);
  body.innerHTML = paged.items.map((row, idx) => {
    const room = examGetRoom(row.roomId);
    const key = `${row.examDate}|${row.examTime}|${row.roomId}`;
    return `<tr>
      <td>${examEsc(examDisplayId(row, idx))}</td>
      <td>${examEsc(row.officer)}</td>
      <td>${examEsc(row.examDate)}</td>
      <td>${examEsc(row.examTime)}</td>
      <td>${examEsc(room?.name || '—')}</td>
      <td>${room?.examSeats ?? '—'}</td>
      <td>${examEsc(row.className)}</td>
      <td>${examEsc(examGroupLabel(row))}</td>
      <td>${examEnrolledCount(row)}</td>
      <td>${examInstructorHtml(row.instructor)}</td>
      <td>专任教师</td>
      <td>${examEsc(examInvigilatorNameAt(row.invigilatorIds, 0))}</td>
      <td>${examEsc(examInvigilatorNameAt(row.invigilatorIds, 1))}</td>
      <td>${examEsc(examInvigilatorNameAt(row.invigilatorIds, 2))}</td>
      <td>${examEsc(row.paperNo || '—')}</td>
      ${examOps([{ label: '座位号', onclick: `focusExamSeatMap('${key}')` }])}
    </tr>`;
  }).join('') || '<tr><td colspan="16">暂无已排考场的课程组</td></tr>';
  examSetPager('exam-seat-pager', 'exam-seat', paged);
  renderExamSeatMap();
}

function queryExamSeatPage() {
  examResetPager('exam-seat');
  renderExamSeatPage();
}
function resetExamSeatQuery() {
  examClearFilterIds([
    'exam-seat-filter-officer', 'exam-seat-filter-building', 'exam-seat-filter-date',
    'exam-seat-filter-course', 'exam-seat-filter-group', 'exam-seat-filter-diff',
    'exam-seat-filter-room'
  ]);
  examSeatFocusKey = '';
  examResetPager('exam-seat');
  renderExamSeatPage();
}

function focusExamSeatMap(key) {
  examSeatFocusKey = key;
  renderExamSeatMap();
}

function renderExamSeatMap() {
  const mount = document.getElementById('exam-seat-map');
  if (!mount) return;
  const groups = examSeatGroups(examSelectedBatchId('exam-seat-filter-batch'));
  const group = groups.find(g => g.key === examSeatFocusKey) || groups[0];
  if (!group) {
    mount.innerHTML = '<p class="exam-empty">暂无座位图</p>';
    return;
  }
  examSeatFocusKey = group.key;
  const seats = group.classes.flatMap(c => (c.seats || []).map(s => ({ ...s, className: c.className, classId: c.id })))
    .sort((a, b) => a.seatNo - b.seatNo);
  mount.innerHTML = `
    <div class="exam-seat-map-head">
      <strong>${examEsc(group.room?.name || '')}</strong>
      <span>${examEsc(group.classes[0].examDate)} ${examEsc(group.classes[0].examTime)}</span>
      <span>座位号跨班连续</span>
    </div>
    <div class="exam-seat-grid">
      ${seats.map(s => `
        <div class="exam-seat ${s.vacant ? 'is-vacant' : ''}">
          <b>${s.seatNo}</b>
          <span>${s.vacant ? '空座' : examEsc(s.name)}</span>
          <small>${examEsc(s.className)}</small>
        </div>
      `).join('')}
    </div>
  `;
}

function renderExamHallPage() {
  examFillBatchSelect('exam-hall-filter-batch');
  examEnsureSortHeaders();
  const body = document.getElementById('exam-hall-body');
  if (!body) return;
  const groups = examSortedRows('exam-hall', examSeatGroups(examSelectedBatchId('exam-hall-filter-batch'))
    .filter(g => g.room?.largeHall || g.classes.length > 1), {
    '序号': g => g.key,
    '考试日期': g => g.classes[0]?.examDate || '',
    '考试时段': g => examSlotOf(g.classes[0]?.examTime),
    '考试时间': g => g.classes[0]?.examTime || '',
    '教室': g => g.room?.name || '',
    '考位数': g => g.room?.examSeats ?? '',
    '课程班个数': g => g.classes.length,
    '考生数': g => g.candidateCount,
    '课程组': g => g.classes.map(c => examGroupLabel(c)).join(' ')
  });
  const paged = examPaginateRows('exam-hall', groups);
  body.innerHTML = paged.items.map((g, idx) => `
    <tr>
      <td>${idx + 1}</td>
      <td>${examEsc(g.classes[0].examDate)}</td>
      <td>${examEsc(examSlotOf(g.classes[0].examTime) || '—')}</td>
      <td>${examEsc(g.classes[0].examTime)}</td>
      <td>${examEsc(g.room?.name || '—')}</td>
      <td>${g.room?.examSeats ?? '—'}</td>
      <td>${g.classes.length}</td>
      <td>${g.candidateCount}</td>
      <td>${g.classes.map(c => examEsc(examGroupLabel(c))).join('、')}</td>
      ${examOps([{ label: '查看', onclick: `openExamHallSeat('${g.key}')` }])}
    </tr>
  `).join('') || '<tr><td colspan="10">暂无大考场安排</td></tr>';
  examSetPager('exam-hall-pager', 'exam-hall', paged);
}

/** 大考场「查看」进入座位页并定位该场次座位图 */
function openExamHallSeat(key) {
  examSeatFocusKey = key;
  goPage('exam-seat');
}

function queryExamHallPage() {
  examResetPager('exam-hall');
  renderExamHallPage();
}
function resetExamHallQuery() {
  examResetPager('exam-hall');
  renderExamHallPage();
}

function renderExamCheckPage() {
  examFillBatchSelect('exam-check-filter-batch');
  examEnsureSortHeaders();
  const body = document.getElementById('exam-check-body');
  if (!body) return;
  const rows = examSortedRows('exam-check', examGeneratedClasses(examSelectedBatchId('exam-check-filter-batch'))
    .filter(row => row.roomId && row.rosterChangedAfterRoom && !row.roomRechecked), examClassSortGetters());
  const paged = examPaginateRows('exam-check', rows);
  body.innerHTML = paged.items.map((row, idx) => {
    const room = examGetRoom(row.roomId);
    const start = `${row.examDate || '—'} ${String(row.examTime || '').slice(0, 5)}`.trim();
    return `<tr>
      <td>${idx + 1}</td>
      <td>${examEsc(row.officer)}</td>
      <td>${examEsc(row.className)}</td>
      <td>${examEsc(examGroupLabel(row))}</td>
      <td>${examInstructorHtml(row.instructor)}</td>
      <td>${examEsc(start)}</td>
      <td>${examEsc(row.rosterUpdatedAt || row.arrangeUpdatedAt || '—')}</td>
      <td>${examEsc(row.rosterChangedAfterRoom ? '名单已变更' : '无')}</td>
      <td>${examEnrolledCount(row)} 人</td>
      <td>${examEsc(room?.name || '—')}</td>
      ${examOps([
        { label: '确认考场', onclick: `confirmExamRoomRecheck('${row.id}')` },
        { label: '模拟退课留空座', onclick: `simulateExamStudentWithdraw('${row.id}')` }
      ])}
    </tr>`;
  }).join('') || '<tr><td colspan="11">暂无需要重检的课程组。可点「模拟名单变更」。</td></tr>';
  examSetPager('exam-check-pager', 'exam-check', paged);
}

function queryExamCheckPage() {
  examResetPager('exam-check');
  renderExamCheckPage();
}
function resetExamCheckQuery() {
  examResetPager('exam-check');
  renderExamCheckPage();
}

function simulateExamRosterChange() {
  const row = examGeneratedClasses().find(c => c.roomId);
  if (!row) {
    alert('请先给至少一个课程班排考场。');
    return;
  }
  row.rosterChangedAfterRoom = true;
  row.roomRechecked = false;
  row.rosterUpdatedAt = `${examToday()} 15:00:00`;
  renderExamCheckPage();
}

function simulateExamStudentWithdraw(classId) {
  const row = examGetClass(classId);
  if (!row) return;
  const seat = [...(row.seats || [])].reverse().find(s => !s.vacant);
  if (!seat) return;
  // 退课后保留原座位号，只把该座标成空座，后面的号不前移
  seat.vacant = true;
  const stu = (row.roster || []).find(s => s.studentNo === seat.studentNo);
  if (stu) stu.withdrawn = true;
  row.rosterChangedAfterRoom = true;
  row.roomRechecked = false;
  row.rosterUpdatedAt = `${examToday()} 15:00:00`;
  renderExamCheckPage();
}

function confirmExamRoomRecheck(classId) {
  const row = examGetClass(classId);
  if (!row) return;
  row.roomRechecked = true;
  row.rosterChangedAfterRoom = false;
  renderExamCheckPage();
}

/** 查询页范围内的学生考试记录：按专业 / 批次 / 性别 / 学号 / 上传名单过滤 */
function examQueryMatchedRecords(batch) {
  const programme = examFilterValue('exam-query-filter-programme');
  const intake = examFilterValue('exam-query-filter-intake');
  const gender = examFilterValue('exam-query-filter-gender');
  const studentNo = examFilterValue('exam-query-filter-student');
  const uploadNos = EXAM_STORE.queryUploadNos || [];
  const rows = [];
  examGeneratedClasses(batch.id).forEach(cls => {
    if (!cls.examDate || !cls.examTime) return;
    const room = examGetRoom(cls.roomId);
    (cls.roster || []).forEach(stu => {
      if (stu.withdrawn) return;
      if (programme && stu.programme !== programme) return;
      if (intake && stu.intake !== intake) return;
      if (gender && stu.gender !== gender) return;
      if (studentNo && !examMatchText(stu.studentNo, studentNo)) return;
      if (uploadNos.length && !uploadNos.includes(stu.studentNo)) return;
      const seat = (cls.seats || []).find(s => s.studentNo === stu.studentNo && !s.vacant);
      rows.push({ cls, room, stu, seat });
    });
  });
  return rows;
}

function examQueryFillStudentOptions(batch) {
  const students = [];
  examGeneratedClasses(batch.id).forEach(cls => {
    (cls.roster || []).forEach(stu => { if (!stu.withdrawn) students.push(stu); });
  });
  examFillSelectOptions('exam-query-filter-programme', students.map(s => s.programme), '不限');
  examFillSelectOptions('exam-query-filter-intake', students.map(s => s.intake), '不限');
}

function examQueryPeriodNo(periodText) {
  const hit = String(periodText || '').match(/\d+/);
  return hit ? Number(hit[0]) : 0;
}

function renderExamQueryPage() {
  examFillBatchSelect('exam-query-filter-batch');
  const batch = examGetBatch(examSelectedBatchId('exam-query-filter-batch'));
  const mode = examFilterValue('exam-query-filter-mode') || 'detail';
  const hint = document.getElementById('exam-query-hint');
  const body = document.getElementById('exam-query-body');
  const head = document.getElementById('exam-query-head');
  const countEl = document.getElementById('exam-query-upload-count');
  if (countEl) countEl.textContent = String((EXAM_STORE.queryUploadNos || []).length);
  if (!body) return;
  if (batch) examQueryFillStudentOptions(batch);
  examEnsureSortHeaders();
  if (!examQueryVisible(batch)) {
    if (hint) hint.textContent = batch?.published
      ? '当前不在师生查询时间窗内，教务查询页不展示安排。'
      : '当前批次未发布，师生不可见考试安排。';
    if (head) head.innerHTML = '<tr><th><span class="ly-th">学号</span></th></tr>';
    body.innerHTML = '<tr><td colspan="12">暂不可查询</td></tr>';
    examSetPager('exam-query-pager', 'exam-query', examPaginateRows('exam-query', []));
    return;
  }
  if (hint) hint.textContent = '已发布且在查询时间窗内。本页用教务视角演示教师/学生可看到的安排。';
  const records = examQueryMatchedRecords(batch);
  if (mode === 'ratio' || mode === 'count') {
    const periods = Array.from({ length: 11 }, (_, i) => i + 1);
    if (head) {
      head.innerHTML = `<tr>
        <th><span class="ly-th">日期 / 节次</span></th>
        ${periods.map(n => `<th><span class="ly-th">${n}</span></th>`).join('')}
      </tr>`;
    }
    const dates = [...new Set(records.map(item => item.cls.examDate).filter(Boolean))].sort();
    const totalStudents = new Set(records.map(item => item.stu.studentNo)).size || 1;
    const grid = dates.map(date => {
      const cells = periods.map(period => {
        const count = records.filter(item => item.cls.examDate === date && examQueryPeriodNo(item.cls.period) === period).length;
        if (mode === 'ratio') return `${Math.round((count / totalStudents) * 100)}%`;
        return String(count);
      });
      return { date, cells };
    });
    const paged = examPaginateRows('exam-query', grid);
    body.innerHTML = paged.items.map(row => `
      <tr>
        <td>${examEsc(row.date)}</td>
        ${row.cells.map(cell => `<td>${examEsc(cell)}</td>`).join('')}
      </tr>
    `).join('') || '<tr><td colspan="12">没有符合条件的统计结果</td></tr>';
    examSetPager('exam-query-pager', 'exam-query', paged);
    return;
  }
  if (head) {
    head.innerHTML = `<tr>
      <th><span class="ly-th">学号</span></th>
      <th><span class="ly-th">姓名</span></th>
      <th><span class="ly-th">学籍异动</span></th>
      <th><span class="ly-th">考试日期</span></th>
      <th><span class="ly-th">星期</span></th>
      <th><span class="ly-th">考试时段</span></th>
      <th><span class="ly-th">考试时间</span></th>
      <th><span class="ly-th">考试地点</span></th>
      <th><span class="ly-th">考试课程</span></th>
      <th><span class="ly-th">课程组</span></th>
      <th><span class="ly-th">考核方式</span></th>
      <th><span class="ly-th">状态</span></th>
    </tr>`;
  }
  const paged = examPaginateRows('exam-query', examSortedRows('exam-query', records, {
    '学号': item => item.stu.studentNo || '',
    '姓名': item => item.stu.name || '',
    '学籍异动': item => item.stu.changeStatus || '',
    '考试日期': item => item.cls.examDate || '',
    '星期': item => examWeekdayLabel(item.cls.examDate),
    '考试时段': item => examSlotOf(item.cls.examTime),
    '考试时间': item => item.cls.examTime || '',
    '考试地点': item => item.room?.name || '',
    '考试课程': item => `${item.cls.courseCode || ''} ${item.cls.className || ''}`.trim(),
    '课程组': item => examGroupLabel(item.cls),
    '考核方式': item => item.cls.paperMode || '',
    '状态': item => item.cls.reviewStatus || ''
  }));
  body.innerHTML = paged.items.map(item => `
    <tr>
      <td>${examEsc(item.stu.studentNo)}</td>
      <td>${examEsc(item.stu.name)}</td>
      <td>${examEsc(item.stu.changeStatus || '无')}</td>
      <td>${examEsc(item.cls.examDate || '—')}</td>
      <td>${examEsc(examWeekdayLabel(item.cls.examDate))}</td>
      <td>${examEsc(examSlotOf(item.cls.examTime) || '—')}</td>
      <td>${examEsc(item.cls.examTime || '—')}</td>
      <td>${examEsc(item.room?.name || '—')}</td>
      <td>${examEsc(item.cls.courseCode)} ${examEsc(item.cls.className)}</td>
      <td>${examEsc(examGroupLabel(item.cls))}</td>
      <td>${examEsc(item.cls.paperMode || '—')}</td>
      <td>${examTag(item.cls.reviewStatus, item.cls.reviewStatus === '已安排' ? 'success' : 'warning')}</td>
    </tr>
  `).join('') || '<tr><td colspan="12">没有符合条件的考试安排</td></tr>';
  examSetPager('exam-query-pager', 'exam-query', paged);
}

function queryExamQueryPage() {
  examResetPager('exam-query');
  renderExamQueryPage();
}
function resetExamQueryPage() {
  examClearFilterIds([
    'exam-query-filter-programme', 'exam-query-filter-intake', 'exam-query-filter-gender',
    'exam-query-filter-student'
  ]);
  const mode = document.getElementById('exam-query-filter-mode');
  if (mode) mode.value = 'detail';
  examResetPager('exam-query');
  renderExamQueryPage();
}

function examStatusFilteredRows() {
  const batchId = examSelectedBatchId('exam-status-filter-batch');
  const officer = examFilterValue('exam-status-filter-officer');
  const code = examFilterValue('exam-status-filter-code');
  const date = examFilterValue('exam-status-filter-date');
  const programme = examFilterValue('exam-status-filter-programme');
  const intake = examFilterValue('exam-status-filter-intake');
  const change = examFilterValue('exam-status-filter-change');
  const kw = examFilterValue('exam-status-filter-kw');
  return (EXAM_STORE.statusRows || []).filter(r => {
    if (r.batchId !== batchId) return false;
    if (officer && r.officer !== officer) return false;
    if (code && r.statusCode !== code) return false;
    if (date && r.examDate !== date) return false;
    if (programme && r.programme !== programme) return false;
    if (intake && r.intake !== intake) return false;
    if (change && r.changeStatus !== change) return false;
    if (kw && !examMatchText(r.studentNo, kw) && !examMatchText(r.studentName, kw) && !examMatchText(r.courseCode, kw) && !examMatchText(r.className, kw)) return false;
    return true;
  });
}

function renderExamStatusPage() {
  examFillBatchSelect('exam-status-filter-batch');
  examHydrateStatusRows();
  const all = EXAM_STORE.statusRows || [];
  examFillSelectOptions('exam-status-filter-officer', all.map(r => r.officer));
  examFillSelectOptions('exam-status-filter-date', all.map(r => r.examDate).filter(Boolean).sort());
  examFillSelectOptions('exam-status-filter-programme', all.map(r => r.programme));
  examFillSelectOptions('exam-status-filter-intake', all.map(r => r.intake));
  examEnsureSortHeaders();
  const body = document.getElementById('exam-status-body');
  if (!body) return;
  const rows = examSortedRows('exam-status', examStatusFilteredRows(), {
    '负责人': r => r.officer || '',
    '课程代码': r => r.courseCode || '',
    '课程班名称': r => r.className || '',
    '课程组': r => r.groupName || r.className || '',
    '教师': r => examInstructorNames(r.instructor).join(' '),
    '学号': r => r.studentNo || '',
    '姓名': r => r.studentName || '',
    '批次': r => r.intake || '',
    '专业': r => r.programme || '',
    '异动': r => r.changeStatus || '',
    '考试情况': r => r.statusCode || '',
    '考试日期': r => r.examDate || '',
    '录入者': r => r.recordedBy || '',
    '录入时间': r => r.recordedAt || ''
  });
  const paged = examPaginateRows('exam-status', rows);
  body.innerHTML = paged.items.map(r => `
    <tr>
      <td>${examEsc(r.officer || '—')}</td>
      <td>${examEsc(r.courseCode)}</td>
      <td>${examEsc(r.className)}</td>
      <td>${examEsc(r.groupName || r.className || '—')}</td>
      <td>${examInstructorHtml(r.instructor)}</td>
      <td>${examEsc(r.studentNo)}</td>
      <td>${examEsc(r.studentName)}</td>
      <td>${examEsc(r.intake || '—')}</td>
      <td>${examEsc(r.programme || '—')}</td>
      <td>${examEsc(r.changeStatus || '无')}</td>
      <td>${examTag(r.statusCode, 'warning')}</td>
      <td>${examEsc(r.examDate || '—')}</td>
      <td>${examEsc(r.recordedBy || '—')}</td>
      <td>${examEsc(r.recordedAt || '—')}</td>
    </tr>
  `).join('') || '<tr><td colspan="14">暂无考试情况记录。请先在考试页生成课程组。</td></tr>';
  examSetPager('exam-status-pager', 'exam-status', paged);
}

function queryExamStatusPage() {
  examResetPager('exam-status');
  renderExamStatusPage();
}
function resetExamStatusQuery() {
  examClearFilterIds([
    'exam-status-filter-officer', 'exam-status-filter-code', 'exam-status-filter-date',
    'exam-status-filter-programme', 'exam-status-filter-intake', 'exam-status-filter-change',
    'exam-status-filter-kw'
  ]);
  examResetPager('exam-status');
  renderExamStatusPage();
}

/** 打开修改记录抽屉，按设置 / 考试 / 考试情况分流 */
function openExamHistoryDrawer(scope) {
  ensureExamStore();
  const body = document.getElementById('exam-history-body');
  const rows = (EXAM_STORE.historyRows || []).filter(item => !scope || item.scope === scope);
  if (body) {
    body.innerHTML = rows.map(item => `
      <tr>
        <td>${examEsc(item.time)}</td>
        <td>${examEsc(item.actor)}</td>
        <td>${examEsc(item.text)}</td>
      </tr>
    `).join('') || '<tr><td colspan="3">暂无修改记录</td></tr>';
  }
  openExamDrawer('modal-exam-history');
}

function examDownloadCsv(filename, headers, rows) {
  const lines = [headers.join(',')].concat(rows.map(cols => cols.map(examCsvCell).join(',')));
  const blob = new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** 考场页导出监考表：当前查询结果里已排考场的行 */
function exportExamInvigilateSheet() {
  const batchId = examSelectedBatchId('exam-room-filter-batch');
  const filters = examClassFilterIds('exam-room');
  const assigned = examFilterValue('exam-room-filter-assigned');
  const rows = examGeneratedClasses(batchId).filter(row => {
    if (!examMatchClassFilters(row, filters)) return false;
    if (assigned === 'yes' && !row.roomId) return false;
    if (assigned === 'no' && row.roomId) return false;
    return true;
  });
  if (!rows.length) {
    alert('没有可导出的监考表记录。');
    return;
  }
  examDownloadCsv('监考表.csv',
    ['ID', '负责人', '课程代码', '课程班名称', '课程组', '任课教师', '修课人数', '考试日期', '考试时间', '考场', '监考'],
    rows.map((row, idx) => [
      examDisplayId(row, idx),
      row.officer,
      row.courseCode,
      row.className,
      examGroupLabel(row),
      examInstructorNames(row.instructor).join(' / '),
      examEnrolledCount(row),
      row.examDate || '',
      row.examTime || '',
      examGetRoom(row.roomId)?.name || '',
      examInvigilatorNames(row.invigilatorIds)
    ])
  );
}

/** 考试情况导出当前查询结果 */
function exportExamStatusPage() {
  const rows = examStatusFilteredRows();
  if (!rows.length) {
    alert('没有可导出的考试情况记录。');
    return;
  }
  examDownloadCsv('考试情况.csv',
    ['负责人', '课程代码', '课程班名称', '课程组', '教师', '学号', '姓名', '批次', '专业', '异动', '考试情况', '考试日期', '录入者', '录入时间'],
    rows.map(r => [
      r.officer, r.courseCode, r.className, r.groupName || r.className, r.instructor,
      r.studentNo, r.studentName, r.intake, r.programme, r.changeStatus,
      r.statusCode, r.examDate, r.recordedBy, r.recordedAt
    ])
  );
}

/** 查询页上传学生名单：按空白 / 逗号拆学号后过滤明细 */
function uploadExamQueryRoster() {
  const input = document.getElementById('exam-query-upload-file');
  const file = input?.files?.[0];
  if (!file) {
    alert('请先选择学生名单文件。');
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    EXAM_STORE.queryUploadNos = String(reader.result || '')
      .split(/[\s,;，；]+/)
      .map(item => item.trim())
      .filter(Boolean);
    queryExamQueryPage();
  };
  reader.readAsText(file);
}

/** 清除已上传名单，恢复全量查询 */
function clearExamQueryRoster() {
  EXAM_STORE.queryUploadNos = [];
  const input = document.getElementById('exam-query-upload-file');
  if (input) input.value = '';
  queryExamQueryPage();
}
