# Tasks

## 1. Catalog freeze with stakeholders

- [ ] 1.1 与财务确认重修费、额外学分费计价规则（按学分/按门/按专业批次），更新 `aao-fee-catalog` 中对应项的 amount status，并在 design 决策表写入确认金额或公式
- [ ] 1.2 与财务确认毕业/学位证书费是否独立收费及金额，更新 catalog 中 `AAO_CERT_FEE` 状态
- [ ] 1.3 与财务确认杂项证明「additional charges」是否有标准价目或仅个案议价，并记录政策来源
- [ ] 1.4 与财务核对费用族代码（或对方会计科目/收费项目编码）是否采纳 design 中的 `AAO_*` 提案，产出对照表附件并引用到 design.md

## 2. Touchpoint mapping worksheets

- [ ] 2.1 按模块列出欠费门禁消费点清单（选课注册、复学/转专业、成绩单/证书发放、毕业典礼放行、杂项申请），对照 `aao-finance-touchpoints` 逐项勾选「已覆盖/待补」
- [ ] 2.2 为期末成绩申诉、重修/超学分加课、证明邮寄三条主路径各画一页「开账→缴费→回执→办结」时序草图，确认与现有人工流程一致处与系统化差异
- [ ] 2.3 明确财务回传形态优先选项（API 回执 / 日批文件 / 人工核销兜底）并写入 design Open Questions 的决议结论

## 3. Source pack for later modules

- [ ] 3.1 整理本 change 引用的源文件索引（Workflow Part A–H、Appeal Form、Add/Drop/Retake Form、Miscellaneous Fees Form、Convocation FAQ），放到 `openspec/changes/aao-fee-finance-prep/references.md` 并核对路径可读
- [ ] 3.2 在后续首个涉及财务的业务提案中引用本 change 的两个 capability specs，验证提案作者能直接复用边界与握手规则（评审时勾选）

## 4. Validation

- [ ] 4.1 运行 `openspec validate aao-fee-finance-prep --strict` 并通过
- [ ] 4.2 与产品/教务确认：学费与住宿费不在 AAO 开账范围、签证费不在 AAO 开账范围——在评审纪要中留一句确认记录
