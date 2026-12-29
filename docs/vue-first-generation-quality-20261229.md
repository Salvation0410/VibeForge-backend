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

Windows TEMP、TMP 取 Resolve-Path tmp/phaseA/quality-temp，JDK 21。重新执行 python scripts/quality/check.py，锁文件、Ruff、Pyright 通过，Python 161 通过，Node 85 通过，Java 29 通过。真实 PostgreSQL 开关开启，开发库配合 conftest 三项离线占位；按 A 同范围在核心环境执行 python -m pytest，展开 test_vue*.py、test_postgres*integration.py、test_spring_tools*.py、test_workflow*.py，另含 test_gateway_and_config.py、test_openai_compatible.py、test_repair_progress.py、test_subgraphs.py、test_tool_contract.py，1563 通过，2 条依赖警告。独立组结果见下节。

## B4 独立验收与结论

实现冻结后用 5 个未参与调参的新题，双格式分别新建 5 个工程。按每种格式第一次启动计入全部失败。下表首审成功以全部启动为分母，单列到达审查的比例。实际完成要求终态成功、逐文件核对与两种宽度 Chrome 操作均通过。原始评估没有预设推广阈值。

| 组 | 启动 | 规划写齐 | 首建通过 | 首审通过 | 通过/到达审查 | 无正式修复成功 | 最终实际完成 | 工具/读/同内容重读 | 预占 | 已知输入/输出 Token | 累计秒 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 开发 text | 5 | 4 | 2 (40%) | 2 (40%) | 2/2 | 2 (40%) | 2 (40%) | 47/1/0 | 56 | 309794/62669 | 401.76 |
| 开发 JSON 同题有效组 | 5 | 5 | 5 (100%) | 3 (60%) | 3/5 | 3 (60%) | 3 (60%) | 60/12/0 | 57 | 358565/77535 | 459.48 |
| 独立 text | 5 | 2 | 0 (0%) | 0 (0%) | 未到达 | 0 (0%) | 0 (0%) | 42/2/0 | 52 | 250159/51373 | 1274.46 |
| 独立 JSON | 5 | 4 | 4 (80%) | 4 (80%) | 4/4 | 4 (80%) | 4 (80%) | 104/66/49 | 76 | 648118/48624 | 1418.08 |

独立题各行按 text / json_object 列出。标签为题名、格式和下列后缀，前缀 run-。文件列为实际写入数/规划数。

| 独立题 | text | json_object | 双宽度实操与源码依据 |
|---|---|---|---|
| booking | 76c52fb1f1 格式失败 7/8，缺 App.vue | f697299351 成功 8/8 | submit/cancel 交给父页，拒绝空名、预约后禁选已占厅、订满、取消重订，余量 2/1/0/1/0 |
| kit | a081724fbf 格式失败 6/8 | 9e97f5a1b6 成功 8/8 | pricing.js 单价 120/40，子组件 update:quantity，最低 0，合计 120/160/满 200 实付 180，减一回 160，重置 0 |
| museum | c4ee641e23 格式失败 11/11 | 3f56cfbd70 成功 11/11 | RouterView 哈希导航，常设/临展排除另一展，分别展开核对北馆与南馆并关闭，恢复全部、返回首页 |
| metric | 897c765aac 格式失败 10/10 | 4a8c42ea08 输入审核不可用，无规划 | 预占 2 次，末状态 cancelled，未生成，不能归因为首建格式；下述补测单列 |
| library | fdb62efcc4 格式失败 6/11 | 55e0091449 成功 11/11 | books.js 六条评分逐项对应，筛选栏命名 v-model，跨页两次收藏、搜索回首页、切换评分排序、取消到 0 |

- 独立 text 五题均为 VUE_MODEL_INVALID_OUTPUT，原始回复含空正文、说明前缀等。未进入构建不能记为编译失败。新题 JSON 首建、无修复和实际完成均比同题 text 高 80 个百分点。对比开发 text 的 40%，独立 JSON 为 80%，题目不同，仅作描述。未观察到明确的依赖、导出、Props、Emits 或 v-model 阻断。构建和实际操作只覆盖列出的路径。
- 补测 supp-metric-json_object-b76fdf2eb2 独立新工程写齐 10/10。数据模块两组分钟序列与题设一致，v-model 联动总额、日均、三柱，Chrome 验证全员 130/43.3、小林 60/20.0、小夏 70/23.3，逐日数值及恢复均正确。首建通过，首审 8192 推理 Token 用尽，空正文 length，QUALITY_REVIEW_INCOMPLETE。14 工具含 4 读，预占 13，已知输入 72672、输出 21404，370.94 秒。没有替代原失败或计入独立成功。
- 23 次启动全部未进入正式修复，0/1/2/3 轮分布为 23/0/0/0，耗尽 0。9 次成功，8 次格式失败、3 次审查截断、2 次账本不可用、1 次输入审核不可用。无自然拒绝、复审或修复收益证据。官网生成阶段两次 file_modify 同批修正锚点跳转，随后格式失败，没有正式修复。开发组与独立组加补测共 20 个有源码的项目、180 个文件，逐文件回读全部一致；最长 Vue 文件 6591 字符，未覆盖大于快照上限的超长组件。12 个有构建的工程共 24 次宽度验收通过，其中 3 个终态失败。没有给无 dist 工程虚构浏览器结果。
- 全部账本共预占 256 次，243 份回调有用量，共输入 1641034、输出 261760，合计 1902794 Token。独立 text、独立 JSON、补测分别有 6、5、2 次预占缺少用量，未知部分不按免费处理。主图耗时累加 3928.67 秒，包含重叠时段。实付费用和精确计费请求数未知。模型工具合计 267 次，不含快照、构建或验收回读。
- 主要成本反例 museum JSON 单题用 41 次预占、445580 输入、15121 输出、518.06 秒。11 写、58 读，9 个不同路径，同路径同全文再次出现 49 次。日志 repeated_read_count=48，因写 App.vue/main.js 前读过样式，非读会清空连续历史；另有 omitted_reread_count=49、visible_repeat_count=0。第 69 个工具后按 INITIAL_NEXT_REPAIR_RESERVE 交验，余额 11。不能把补读全算无效或断言已解决。未借此重开 A 或更改读阈值。
- 对照说明当前供应商可通过首建 JSON 格式减少格式终止，但令牌和工具消耗提高，辅助重写、审查输出长度、供应商兼容性和业务漏检仍有风险。保留生产默认 text。各题各格式仅一次，不能外推总体概率。独立题今后仅作回归。C 尚未启动，建议先按总交接固化 R15。阶段 B 未加入浏览器门禁、回滚或生产续跑。

### 额外验证与复核

全量 uv run --frozen pytest -q 首跑 3994 通过、11 跳过、2 失败。客服禁用导入子进程超过 20 秒，原因未确认；RAG 输出边界夹具位于仓库 tmp 内，safe_output 按设计接受，未满足测试要求的外部路径前提。保持 TEMP/TMP 原设置，pytest --basetemp 指向 ai-service/.pytest_cache 下唯一新目录，单独复测 test_customer_service_health.py 的 test_disabled_app_does_not_import_customer_service_runtime_modules 和 test_rag_evaluation_workflow.py 的 test_output_cannot_escape_ignored_directory，2 通过，2 条依赖警告。未改断言、超时及路径保护，不声称全量首跑通过。

本机 tmp/phaseB 下 metrics.py 读取结束后的账本和事件，默认把 supp 合入 JSON 汇总，上表已单独拆出；audit.log 保存每工程核对数。chrome.cjs 和 actions.cjs 是本批具体 DOM 的操作夹具，不能无条件用于另一批生成物。初版 devchrome.log 的错误断言以 dev2.log 复测为准。各次验收原始记录留在本机，不提交工程、原始模型正文或私人环境。
