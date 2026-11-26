# Vue修复预读与末项交验实施计划

**目标：** 让必要第四依赖可在承诺写工作集前有界读取，最后合法声明直接进入原验证。

**架构：** vue_repair_workset.py负责私有计数、范围及完成动作；循环沿原分支处理finish，无新工具/API/父状态。模型提示和固定反馈与服务端资格一致。

**技术栈：** Python、LangGraph、pytest，Spring工具网关及真实模型审计代理。

## 1. 反例与状态转换

- [x] 新建tests/test_vue_repair_preread.py。用initial_repair_work、prepare_work_turn、asdict(ModelTurn)回放两批共4个清单内file_read，无repairPlan可执行；第五次拒绝且输入不变。
- [x] 回放混合写/目录/清单外/穿越批次、建计划后外读、旧状态缺字段、取消及剩余最后工具，不能执行部分批次。
- [x] 最后一项成功写入后completed_issue_index=0返回finish；非末项返回continue并为下一问题恢复4次，未写入/重复/跳项继续拒绝。
- [x] 在旧源码运行专项确认失败，保留红灯日志。
- [x] initial_repair_work新增pre_read_count=0；repair_work_payload只投影phase/preReadRemaining；prepare_work_turn在plan为空、无active且全为file_read时验证清单及计数，接受后累计；最后合法声明返回finish；finish_work_batch仅活动集累积纯读批次。

## 2. 模型指引与集成

- [x] tool_contract.py中文修复规则说明最多4次预读/原共享预算，建立计划关闭窗口、末项直接交验；涉及范围英文注释改中文。
- [x] vue_repair_feedback.py为无活动计划且仍有预读窗口提供固定反馈，活动集依旧禁止外读；全部声明后提示不重复声明。循环原finish分支处理最终合法声明，不旁路图片/文件检查。
- [x] 测试实际子图4读+写+最后声明，无额外结束模型调用；父图仍实际构建与Reviewer、唯一终态；checkpoint在预读批次首工具后重建不重复执行/不重置额度。
- [x] 运行新专项及原工作集、拒绝原因、定向反馈、上下文、普通修改与修复保护测试。执行全量pytest、compileall、uv lock --check和git diff --check，已知失败保留HEAD对照证据。

## 3. 文档、真实验收与交付

- [x] 同步AI README、AGENTS当前规则，追加逐轮真实交接，不修改历史结果。
- [x] 保持60/3，复用231起无限额账本；重启审计代理及当前代码Python，正常SSE修复上轮失败应用、新建自然应用。记录所有请求ID、供应商增量、工具、修复与最终结果。
- [x] 通过Spring网关重建/快照，浏览器核对实际页面与关键交互；失败不手改产物。停止临时代理、恢复正常Python上游、确认Docker/Spring/Python健康。
- [x] 核对独立前端用户修改未动，中文Conventional Commit仅提交本轮代码、测试、设计和文档；最终明确实际收益及未通过项。
