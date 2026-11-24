# Vue 工作集越界定向反馈实施计划

> 使用 executing-plans 在当前专用分支逐项实施；用户已确认推荐方案，不另开会话或委派任务。

**Goal:** 区分写入前后的工作集越界固定反馈，保留所有门禁和原预算。

**Architecture:** 将现有反馈选择提取为纯函数，只依据固定拒绝原因和已接受工作集的active_write选择文本；Vue节点仍先整批校验再决定纠偏或终止。无新增状态、接口、事件或日志字段。

**Tech Stack:** Python / pytest / LangGraph；真实调用使用原Spring工具与验收代理。

- [x] 1. 新建tests/test_vue_outside_workset_feedback.py，利用现有make_nodes/active_work夹具，覆盖未写/已写的混合越界批次不执行、活动计划不变、固定反馈不含参数、第三次拒绝终止；先运行确认因缺少新反馈而失败。
- [x] 2. 新建orchestration/vue_repair_feedback.py，提供repair_plan_feedback(reason,work)。仅TOOL_OUTSIDE_WORKSET按work.get("active_write") is True选择两段固定文本；搬移原WORKSET_SWITCH_BEFORE_WRITE及通用文本不改内容。节点改为repair_plan_feedback(exc.reason,loop["repair_work"])，不使用失败turn。
- [x] 3. 回放合法原集写入、写后换集、完成声明；回归原其他拒绝反馈、两次共享纠偏、诊断白名单及取消。执行uv run pytest tests/test_vue_outside_workset_feedback.py tests/test_vue_plan_rejection_diagnostics.py tests/test_vue_repair_workset.py tests/test_vue_build_repair.py tests/test_vue_repair_read_stall.py tests/test_vue_repair_budget_yield.py tests/test_verification_history.py -o addopts='' -q；测试进程修复默认设置2，私有服务保持3。
- [x] 4. 更新README、AGENTS及方案状态；执行compileall、uv lock --check与git diff --check。根据改动影响扩大至Vue及工作流专项，保留此前小窗口基线失败，不增加本轮无关改动。
- [x] 5. 原账本剩9次；启动代理、重启Python并等ready，再通过正常SSE在旧失败应用验证硬错误修复；不重新生成账本或绕过上限。记录成功/失败、实际工具与供应商调用、写入及验证阶段；无论结果均恢复正常Python并停止代理。
- [x] 6. 更新真实验收交接，说明效果和未覆盖项，复核并提交本轮代码及文档；不提交私有配置或日志，不手工修补生成目录。
