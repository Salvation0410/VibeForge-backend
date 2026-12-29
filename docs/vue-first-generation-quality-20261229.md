# Vue 首次生成质量 · 2026-12-29

分支 `codex/vue-first-generation-quality` 从 fetch 后的 `github/dev@38366c3` 创建。该合并提交双亲为 6ba6ed2 和 b6c616e，树与后者相同。保留原两份未跟踪文档。原 8123、8000、5173 不参与实验。首次启动 8124 时未注入本机连接参数，MySQL 连接失败，复用原隔离启动函数后成功。一次本机脚本生成因系统 Python 别名失败，改用开发环境解释器，未产生模型调用。

## B1 方法与可复查入口

[样本清单](../ai-service/evaluation/vue-first-generation-v1.json) 每题拼接 suffix，固定 VUE_PROJECT、空会话和空 metadata，各用新 ID。每次只跑一次主图，原始模型回复、用量、工具参数与结果、快照、终态保存在本机 tmp/phaseB/run-标签/events.jsonl，预占在同目录 ledger.json，均不提交。tmp/phaseB/run.ps1 与 hold.ps1 调用 run.py / hold.py，显式 --unlimited，使用 scripts/acceptance_model_proxy.py 的 create_app 和 BudgetLedger，独占目录、发送前持久化，代理客户端不自动重试。开发组首轮用原始分支，第二轮仅开启 AI_SERVICE_VUE_INITIAL_RESPONSE_FORMAT=json_object。独立组用同一改后代码显式选择两种模式。各组同一模型和温度，生产上下文默认 65536，本机有覆盖。输出 40960，普通 8192，共享 80 工具，批次 2，最多 3 修复，预留 12/4，首建历史 24 KiB。并发及 npm 缓存不同，耗时不作单变量收益。未取得实际费用。

使用 JDK 21 的 Spring 8124、真实 MySQL/Redis 和本分支 Python GenerationWorkflow.run，测试辅助仅组装内存 checkpoint、取消登记和调用记录。未经过外部 SSE、登录、部署或生产恢复。input.py 先取 artifact_context，断言 exists=false；subgraphs/vue.py 启用正式依赖投影，vue_tool_loop.py 根据规划、已写和待写生成下一批，vue_dependency_projection.py 在预算内放入依赖。verification.py 通过 InternalAiToolsController 调用 VueProjectBuilder 强制构建、组件检查、VueSourceSnapshotReader 和审查。源码写入与读取都经 Spring。主图调用结束后 audit.py 重新读取每个文件，按写入及替换重放核对全文、路径集合与快照截断。Chrome 159 通过本机 Playwright 加载同 ID 的 dist，拦截到本地静态文件，390×844 和 1366×844，各跑真实操作并检查页面异常与根宽。无构建不手动补建。构建通过但终态失败的页面可做诊断，不计业务完成。

## B2 与 B3 首建格式修复

1. 为什么修。基线官网规划首次有说明前缀，写齐后又两次空正文；库存页三次空正文，包括写齐后的收尾；看板一次空正文、两次 JSON 前说明，止于 6/10。均触发 VUE_MODEL_INVALID_OUTPUT。格式错误按阶段累计，不因中间成功写入清零。无法从空正文推断供应商内部原因。后台和购物车各有两次空正文但恢复。没有发现确定性的规划漏项、构建导出或组件契约阻断。未建成的项目无法判定其构建或功能。多次辅助重写 length，按原降级处理，不能混同生成截断。
2. 怎么解决。config.py 和 .env.example 新增独立首建响应格式，openai_compatible.py 仅在正式依赖投影、明确空基线和 plan_files/write_files 同时成立时可选供应商 JSON 对象。默认 text；不容错提取 JSON、不把空正文当成完成，不影响已有工程、修复或审查。直接解决格式约束，不改变历史、提示、重试次数或质量标准。
3. 如何验证。test_openai_compatible.py 固定空正文、说明前缀和无效字段，改前 7 失败，改后 19 通过。对照 5 个有效运行均写齐并首建通过。工单与库存首审均在 8192 输出全部用于推理后 length，QUALITY_REVIEW_INCOMPLETE，未进入修复。两次额外启动 board-71512ab67c、catalog-9099056ae6 在输入审核后遇到 ACCEPTANCE_LEDGER_UNAVAILABLE，拒绝后续发送，各预占 1 次，合计输入 1726、输出 155、3.95 秒。保留原账本，停止运行中读取账本并重新独立执行，未证实 Windows 文件占用是根因。按全部 7 次启动计算首建 5/7、完成 3/7。

| 开发题 | text 标签及结果 | json_object 标签及结果 | Chrome 操作 |
|---|---|---|---|
| site | 3ba5d580cb 格式失败 11/11 | baabbea25e 成功 11/11 | 哈希导航，展开两灯额定功率 12W/18W、收起、回首页 |
| cart | 300f148087 成功 9/9 | 7ee37bdf61 成功 9/9 | 加两青一红、减一、逐项移除，3 件 110 → 2 件 80 → 1 → 0 |
| admin | a8df53649b 成功 8/8 | afd45eb5a4 审查截断 8/8 | 拒绝空标题，新增、编辑、删除，2 → 3 → 2 |
| board | 6ba04fbbf3 格式失败 6/10 | 8febff6133 成功 10/10 | 全部、东、西、恢复，总额 110/30/80/110 与逐月值同步 |
| catalog | 642ce26119 格式失败 10/10 | 929d6a28bd 审查截断 10/10 | 翻页、升降序、纸类和青字组合、重置 |

开发组 92 个文件逐一与快照、写入重放相符，无额外快照文件或截断。7 个有 dist 的工程双宽度操作均通过。首版脚本把 role=radio 当按钮、把收起后保留的功率摘要当作详情，按实际角色与“额定功率”字段修正后复核通过。未改工程。两组正式修复均 0 次。按 5 题计首建 40% → 100%，首审通过、无修复成功与实际完成均 40% → 60%。按到达审查计 2/2 → 3/5。工具 47 → 60，其中读 1 → 12，同路径同内容重复读均 0。预占 56 → 57，输入 309794 → 358565，输出 62669 → 77535，主图累计 401.76 → 459.48 秒。失败提前退出压低基线消耗。

## 自动回归

Windows TEMP、TMP 取 Resolve-Path tmp/phaseA/quality-temp，JDK 21。重新执行 python scripts/quality/check.py，锁文件、Ruff、Pyright 通过，Python 161 通过，Node 85 通过，Java 29 通过。真实 PostgreSQL 开关开启，开发库配合 conftest 三项离线占位；按 A 同范围在核心环境执行 python -m pytest，展开 test_vue*.py、test_postgres*integration.py、test_spring_tools*.py、test_workflow*.py，另含 test_gateway_and_config.py、test_openai_compatible.py、test_repair_progress.py、test_subgraphs.py、test_tool_contract.py，1563 通过，2 条依赖警告。独立组验收进行中。
