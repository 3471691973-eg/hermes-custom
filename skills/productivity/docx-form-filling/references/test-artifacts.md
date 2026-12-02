# Software-test deliverable set (Chinese coursework / project style)

Three artefacts, one ID scheme. Deliver them together; each is useless alone.

| Artefact | Format | Why that format |
|---|---|---|
| 项目测试表（测试人员 + 测试项） | xlsx | sortable/filterable, 分工 + 用例 + 统计 |
| BUG 记录表 | docx | one record per bug, 截图 must go in |
| BUG 修改情况追踪表 | xlsx | lifecycle columns + dashboard |

## 项目测试表 sheets

- **填写说明**: workflow, ID rules, which columns are formulas, row-range caveat.
- **测试人员分工**: 序号 / 姓名 / 角色（测试负责人·功能·接口·性能·兼容·安全·验收）/ 负责模块 / 分配用例数 / 已执行用例数 / 执行进度 / 联系方式 / 测试账号环境 / 备注. The three count columns are `COUNTIF`/`COUNTIFS` on the 用例表 by 测试人员, so 分工 never drifts from 明细.
- **测试项清单**: 模块 → 测试项 → 测试内容要点 → 测试类型 → 优先级(P0–P3) → 负责人 → 预计用例数 → 计划起止 → 完成状态(未开始/进行中/已完成/阻塞). This is the sheet that answers "谁测什么".
- **测试用例表**: 用例编号(TC-模块缩写-001) / 所属模块 / 测试项 / 标题 / 前置条件 / 步骤 / 预期结果 / 优先级 / 类型 / 执行方式(手工·自动化) / 测试人员 / 环境 / 执行结果(未执行·通过·失败·阻塞·跳过) / 执行日期 / 关联BUG编号 / 备注.
- **统计看板**: 用例总数 / 已执行 / 执行率 / 通过率(占已执行) / 按优先级 / 按模块（模块名手填、公式统计）. All formulas.

Scope note: 测试整个项目 means 模块→测试项→用例 across 功能/界面/兼容性/性能/安全/易用性. If the user disambiguates away from 测试接口, do not organise by endpoint.

## BUG 记录表 (Word, 2 pages per record)

1. 基本信息: 编号 / 关联用例 / 模块 / 功能点 / 缺陷类型 / 严重程度 / 发现人 / 日期 / 环境 / 状态 / 指派 / 优先级.
2. 问题描述: 摘要(1.1cm) + 详细描述.
3. 复现步骤: 前置条件 / 操作步骤(编号列表) / 预期结果 / 实际结果 / 复现概率(必现·偶现 n/m).
4. 证据材料: one large bordered cell for screenshots.
5. 缺陷处理 (开发): 根因 / 修复方案 / 修改文件与 commit / 修复人 / 日期 / 版本 / 是否影响其他模块.
6. 验证结论 (测试): 通过·不通过 / 验证人 / 日期 / 回归范围 / 验证说明.

## BUG 修改情况追踪表 columns (lifecycle order)

编号 / 关联用例 / 模块 / 标题 / 描述 / 复现步骤 / 严重程度(致命·严重·一般·轻微) / 优先级(高中低) / 缺陷类型 / 发现人 / 发现日期 / 发现版本 / 环境 / 指派给 / 状态 / 修复人 / 修复日期 / 修复版本 / 根因与修复说明 / 验证人 / 验证日期 / 验证结论 / 关闭日期 / 重开次数 / 处理耗时(天，公式) / 备注.

状态机: 新建 → 已确认 → 修复中 → 已修复 → 待验证 → 已验证关闭；验证不通过回到 重开 并累加次数；延期 和 非缺陷(需备注原因) 是另外两个终态。

## Linkage rules

- BUG 编号 identical in the Word record, the tracker, and the 用例表's 关联BUG编号. Say this in 说明 on both files.
- 用例编号 is the join key between 分工/清单/明细.
- Both workbooks carry 2–3 grey 示例行 with realistic content (a passed case, a failed case with a bug ID, a bug in 待验证) so the fill-in format is unambiguous — and "示例行，可删除" in 备注.
