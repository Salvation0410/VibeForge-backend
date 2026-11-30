# 新建 Vue 项目生成可靠性优化交接

2026 年 11 月 26 日。工作分支 `codex/python-ai-only`。前一轮失败分析见 [新建 Vue 项目失败分析](vue-new-project-failure-analysis-20261126.md)。本轮读取了交接和 `github/codex/python-ai-only..HEAD` 的七条提交，重点核对托管补丁、预读和预算。远端可读分支未暴露 PR refs，未取得 PR 评论和审批记录。

## 已实施

- 正式 Vue 单 Reviewer 默认对同一候选最多做一次格式纠偏。只有白名单格式错误触发。可以通过 `AI_SERVICE_VUE_REVIEW_FORMAT_RETRY=false` 关闭。传输默认 `text`，支持时可按请求使用 `AI_SERVICE_VUE_REVIEW_RESPONSE_FORMAT=json_object`，判定仍经本地严格校验。记录尝试序号、结束原因和有限 schema 类别。纠偏消耗模型调用，工具上限维持 60 次，正式源码修复上限维持三次。
- 强制 Vue 构建在 props、事件和锚点检查后查找可确定同屏的重复字面 ID。互斥分支、循环、动态 ID、惰性模板、未知组件和不完整入口等场景保守跳过。明确冲突返回 `VUE_DUPLICATE_ID`，检查环境异常返回 `VUE_SOURCE_CHECK_UNAVAILABLE`。
- npm 报 Rollup 缺失导出时，只在可信 AST 与报错中的导入方、导出方及符号一致时附加证据。常规构建失败保留原路径。重复 ID 与缺失导出通过有界 `sourceIssues` 进入私有托管补丁阶段，要求完整快照中两条路径均可用。Spring 和 Python 应同步更新。
- 托管补丁沿精确替换语义处理。JSON、载荷及匹配错误现在有固定类别和对应纠偏语句。新增代码的提示示范如何用非空的相邻片段作为替换锚点。纠偏使用原格式重试额度，日志只记录枚举。

- 首次生成有共享数据的页面时，提示模型先写数据模块。消费组件未看到完整模块时，先读取并核对实际导出、字段与类型。

## 真实模型验收

测试使用相同的中文电商运营后台需求，经正常业务入口创建应用。真实试验将 Vue 单 Reviewer 设为 `json_object`，复用原验收账本。账本包含创建应用时的请求，表中模型次数仅计 SSE 请求期间的增量。

| 样本 | 请求 ID | 观察结果 |
| --- | --- | --- |
| `483410605838532608` | `28685431-5ee2-46b9-a893-82b83413d5cf` | 21 次模型调用，114.766 秒。必填属性修复后命中 `VUE_DUPLICATE_ID`，托管处理两项证据后构建通过。第 2 轮 Reviewer 首次返回合法 `REPAIR`，识别 4 个 `FUNCTIONAL_ERROR`。第 3 轮补丁遭拒，以一个 `business-error`、台账 `FAILED`、`VUE_REPAIR_PLAN_INVALID` 结束。 |
| `483412348844482560` | `c53168af-1f24-4aca-a6ca-722ca94d01c6` | 14 次模型调用，63.094 秒。首轮构建缺少 `statusOptions`，Rollup 与 AST 同时确认 `src/App.vue` 和 `src/data/mockData.js`，确实进入托管补丁。三次 patch 响应均落到当时的 `PROTOCOL_OR_LIMIT`，以一个 `business-error`、台账 `FAILED`、`VUE_REPAIR_PLAN_INVALID` 结束。独立强制构建复现同一证据。 |
| `483413169959182336` | `f1790b5a-3407-49ac-9ed5-2bc20c930905` | 17 次模型调用，86.328 秒。托管补丁解决 `overview` 缺失导出，后续两轮处理必填属性。23/60 次工具、3/3 轮正式修复后强制构建通过。单 Reviewer 首次返回合法 `REPAIR`，有 4 个 `FUNCTIONAL_ERROR`。SSE 一个 `business-error`，台账 `FAILED`，错误为 `QUALITY_REVIEW_FAILED`。 |
| `483414336126689280` | `3acbaf50-1699-4d8b-b174-08912d385ace` | 26 次模型调用，91.079 秒。首轮包含 1 次读取和 12 次写入。必填属性与重复 ID 修复后构建通过，Reviewer 首次返回合法 `REPAIR`，有 4 个功能或技术问题。正式修复累计 3/3 轮、39/60 次工具。最后一轮补丁后 `src/components/OrderStatusStats.vue:57:3` 出现 `Invalid end tag`，以一个 `business-error`、台账 `FAILED`、`VUE_NPM_BUILD_FAILED` 结束。独立强制构建复现。 |

第一个样本在浏览器中有 10 行订单，按订单号搜索通过，390px 视口没有页面根节点横向溢出。图表没有渲染，状态筛选未通过，详情无法打开。实际数据使用 `value`、`status` 和 `products`，消费者分别读取 `sales`、`statusKey` 和 `items`。最后一个字段是数字，详情尝试调用数组 `reduce`，图表则对 `undefined` 调用 `toLocaleString`。这些现象解释了构建通过后仍需功能修复。源码与浏览器证据保存在本地验收目录。

第三个样本在 Edge 中有一个销售趋势标题，已渲染元素无重复 ID，已渲染的 `aria-labelledby` 都有唯一目标。10 行订单，订单号搜索与单一实际状态筛选通过。390px 视口的页面根节点无横向溢出。趋势图仍未渲染，详情仍未打开，控制台分别报告读取 `toLocaleString` 与 `reduce` 时遇到 `undefined`。客户搜索未单独检查。四个样本均无 `done`，本轮新建应用验收未达标。JSON object 模式在实际到达 Reviewer 的三个样本被供应商接受，三次均首次通过本地解析。单次纠偏路径由离线测试覆盖。

报告、重建结果、脱敏状态、源码快照和浏览器记录位于本机 `tmp/vue-build-workset-20261124/round11-new-20261126-*`、`round12-new-20261126-*`、`round13-new-20261126-*`、`round14-new-20261126-*`。同一账本从 416 增至 502。

## 回归与运行

- Node Vue 检查器共 105 项通过，含历史重复 ID 形状、互斥分支、组件重复挂载及具名导入。
- Maven Vue 构建、内部工具专项 104 项，101 通过、3 跳过。包括 Rollup 文案与 AST 证据一致和不一致的分支。
- Python 专项 170 项通过，按已知基线排除 18k 小窗口用例。最终全量回归为 3068 通过、30 跳过、2 个已知失败，分别是 `test_graph_suppresses_callbacks_and_records_actual_terminal[failed-failed-2-0]` 与 `test_vue_projection_respects_small_window_and_repair_artifact`。18k 用例没有因本轮调整放宽预算。

- 验收结束后已关闭临时计数代理。Python 恢复正常上游配置，ready 返回 200。Spring 使用当前构建，预览接口返回 200。

## 剩余工作

首要风险是局部补丁写入后引入新的 Vue 语法错误。补丁命中检查只能验证精确替换。建议在 Spring 的可信 Vue 解析边界增加候选 SFC 语法预检，在写入前检查改动文件，把固定诊断交回本轮补丁纠偏。这个方案需要覆盖原文件已非法、检查器不可用和多文件候选的处理。跨文件数据接口也需固定夹具，覆盖缺失导出、字段及类型不一致。图表数量与日期范围、状态筛选、订单号和客户搜索、详情关闭及窄屏以实际浏览器行为作为验收条件。使用新的应用 ID，沿正常生成入口获取唯一成功终态和 Reviewer 结果。
