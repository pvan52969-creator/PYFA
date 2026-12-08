# Tasks

## 1. 节次类型文案对齐

- [x] 1.1 将 `#modal-schedule-period` 标签「节次备注」改为「节次类型」（注释保留旧名原因），并核对页头 subtitle 不再写「节次备注」；打开新增弹窗可见新标签
- [x] 1.2 若 `scripts/generate-schedule-prd.mjs` 仍输出「节次备注」，改为「节次类型」并注释旧名；检索脚本内无残留「节次备注」作为现行字段名

## 2. 课表密度身份筛改为文本

- [x] 2.1 改 `buildScheduleStudentDensityFilterHtml`：学号/姓名改为 `<input type="text">`；注释弃用对应 `buildScheduleDensityMsHtml`；`studentReadyKey` 升版；刷新学生密度页可见文本框
- [x] 2.2 改 `buildScheduleTeacherDensityFilterHtml`：工号/姓名改为文本输入；`teacherReadyKey` 升版；刷新教师密度页可见文本框
- [x] 2.3 更新 `getScheduleStudentDensityFilters` / `getScheduleTeacherDensityFilters`、reset/fill 路径：身份维读 input 值，注释弃用 MS selected；输入学号片段查询后矩阵按人收窄（或空结果），不再依赖勾选下拉

## 3. 按教师排工号文案

- [x] 3.1 将 `#schedule-teacher-filter-id` 的 label/placeholder「教工号」改为「教师工号」；列表表头仍为「教师工号」且筛选区文案一致

## 4. 集成核对

- [x] 4.1 对照调课密度抽屉 `#modal-adjustment-density`：两侧身份维均为文本输入；枚举维多选仍可用；导出仍按当前查询结果
