# 自审备查（post-c-audit apply）

日期：2026-12-11  
变更：`schedule-prd-post-c-audit-hardening`  
Human：冲突筛「场地类型冲突」保留中文（B）；学校暂未给英文名。

## 覆盖率

| 项 | 结果 |
| --- | --- |
| 静态抽样 label/th | 门禁脚本目标 ≥95%（入学批次/教师/教室开放） |
| 动态页分项 | 课表密度两 Tab 手写分列；联合弹窗手写 |
| 成册右键分侧 | 时间：查看冲突等 6 项；教室：锁定/撤回；未串侧 |
| 词表 | 密度「学年学期」；「场地类型冲突」按 B 保留 |

## 命令

```bash
node scripts/gate-schedule-prd-prototype-coverage.mjs
```

## 手写保护区

- `time-setting` / `density-query` / `joint`：`implement-schedule-prd-c-flagship.mjs` SKIP
