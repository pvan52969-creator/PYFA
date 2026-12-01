# Tasks

## 1. State and copy

- [x] 1.1 Add batch-course optional teaching-group filter state (default all groups) and wire clear-on-course-change; verify changing course resets the filter
- [x] 1.2 Update empty-hit / tip copy to say「无匹配该时间模式的课堂」when generate finds zero rows; verify message appears for a pattern that misses all groups

## 2. Pattern match and group filter

- [x] 2.1 Restrict `getAdjustmentBatchCourseSourceOptions` to optional group filter (task id / group key) while keeping large-period keys; verify Day/period options shrink when filtering to one heterogeneous group
- [x] 2.2 Restrict `collectAdjustmentBatchCourseHits` the same way; verify Wed-only pattern hits Group A and skips Friday-only Group B without filter, and skips B when filter is A-only even if times later coincide
- [x] 2.3 Keep preview 课程组 column filled from hit group label; verify both shared-pattern multi-group and single-group filter cases show correct group text

## 3. Group filter UI

- [x] 3.1 Add optional「课程组」multi-select (or ss-multi) on the course tab after course pick, options from selected class's teaching groups; verify locked until course selected with other form gates
- [x] 3.2 On filter change, refresh source periods/weekdays and clear generated preview; verify stale preview does not remain

## 4. Dropdown overlay

- [x] 4.1 Fix `#modal-adjustment-batch` ss-multi open menu stacking/overflow so Day and large-period menus are not visually fused with the preview table headers/empty cell; verify opening target period and target Day menus leaves table chrome distinguishable

## 5. Smoke

- [x] 5.1 Walk: pick class with two different group times → choose shared or unshared pattern → generate → confirm only matching groups → submit writes large-period span; verify ignore-secondary-slots still toggles source options
