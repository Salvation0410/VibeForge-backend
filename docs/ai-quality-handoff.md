# AI 质量治理与生成效果优化交接

## 接手先看这里

阶段 B 见[首次生成基线、格式对照与逐轮记录](vue-first-generation-quality-20261229.md)。阶段 A 见[验收、逐轮处理与已知失败](vue-format-comparison-20261229.md)。**每轮修复都必须在交接记录和给用户的汇报中写清为什么修复、怎么解决、如何验证。** 具体要求见[每轮自动回写规则](#每轮自动回写规则)。

| 项目 | 当前记录 |
|---|---|
| 最近更新 | 2026-12-29，效果优化 B 完成独立验收 |
| 起始基线 | 后端仓库 `dev@ca9ccd0`，交接分支 `codex/ai-quality-handoff` |
| 当前进度 | 四个治理阶段已验收 4/4。A 已验收。B 已完成首建格式独立验收，保留默认 text。 |
| 下一项 | **C** 尚未启动。先用 Playwright 固化 R15，然后按路线扩大实际交互回归。 |
| 未决事项 | PR #3–6 已合入 dev。首建有格式失败和审查截断。text 有格式失败，自由文本存在源数据未改而复审和浏览器均通过的反例。读书清单浏览器未验。 |
| 后续顺序 | 1 质量基础 → 2 工作流状态 → 3 历史回归 → 4 自动门禁 → A 降低重复读取 → B 提高首次成功率 → C 验证实际功能 |

用户要求按顺序推进。每轮可以完成一项或多项，前一阶段验收有证据后再进入下一阶段。新会话先读 [仓库协作规则](../AGENTS.md) 和本页，核对实际分支、最近提交及工作区。若交接分支尚未合入目标分支，保留其依赖关系，避免从缺少本页的旧基线重新开始。按仓库规则为本轮建独立分支。

## 2026-12-29 主图核验与末轮补写

codex/vue-final-repair-evaluation@220e2e1 依赖 446e700 及前两轮尚未合入 dev 的摘要网关和中文目标解析。默认启用严格明确替换核验，需同步更新 Spring/Python。末轮只对明确尚未写入的反馈路径使用剩余完整批次。工具上限可配到 120，默认仍 80、每批 2、三次修复。已有 Vue 普通修改生成可选 json_object，默认 text，未改本机私有配置。隔离 8124 已关闭，原 8123、8000、5173 保留，未切换常驻服务版本。

[10 个工程的逐轮数据与限制](vue-task-completeness-20261228.md)。固定回放第 76 次差一家，第 77 次补齐后复审。真实 ready80 在 68 次真实审查通过时仅改 42 家，独立核验触发三轮修复，第 78 次完成。ready120 两次无需修复。三次文件及 Chrome 均通过。两次 plain120 格式失败，另一次早期 guard80 最终构建未见回包。542 次请求、541 份用量。不能按小样本推广默认额度或将合成分店结论外推至自由文本。

统一门禁 scripts/quality/check.py 通过 Python 161、Node 85、Java 29。Windows 临时目录跨盘时 Node 夹具清理失败两次，进程级 TEMP/TMP 改为仓库 tmp/phaseA/quality-temp 后整套通过。扩展回归包含 test_vue*、test_tool_contract、test_spring_tools*、test_subgraphs、test_gateway_and_config、test_workflow*、test_openai_compatible。初跑 1493 通过、2 跳过。单开 PG 开关导致离线占位配置失效，恢复占位后旧连接仍有两项鉴权失败。使用本机启动脚本相同的开发库连接并保留离线网关占位，AI_SERVICE_POSTGRES_INTEGRATION=true 下最终 1495 通过、2 警告。PG 验证为既有诊断写入与回滚，新增目标基线仅做序列化往返。

A 尚余真实复杂组件、普通修复自然拒绝与浏览器复验、真实 checkpoint 中断恢复、每批及其他预留单变量对照。继续从 plain120 两个格式失败样本和可选 JSON 模式出发核对跨场景成本和供应商兼容性。B、C 未启动。

## 2026-12-29 修复预留与剩余工具

codex/vue-repair-reserve-evaluation@75106a2 依赖尚未合入 dev 的 cc4f488。固定回放四组确认预留与总量均可能限制完成。真实 48 家默认组完成 47 家，剩 4 次却无修复轮次。预留 4 组完成 43 家，工具用尽。首轮完成度不同，不能直接比较优劣。两组 Chrome 均确认漏改，隔离核验均阻止误报。7 次真实审查全部通过。独立诊断仅用于实验，生产行为未改。见[实验记录、费用及失败现场](vue-task-completeness-20261228.md)。

核心环境 pytest 展开 test_vue*.py、test_tool_contract.py、test_spring_tools*.py，1289 通过、2 跳过、2 警告。未重跑 Java 单测。隔离 8124 已关闭。下一步回放 76 次尚差一家的末轮交验，另测总量；普通修复自然拒绝、恢复与复杂联动仍待验。A 未总验收。

## 2026-12-29 中文明确替换与修复耗尽

codex/vue-explicit-edit-scope 依赖尚未合入 dev 的 codex/vue-snapshot-evidence@f0b892e。2d2a133 在 Spring 同一份源码上计算字面替换前后摘要，db0841f 用完整匹配的中文原文和已有 Vue 清单推导目标。仅实验启用。工具与修复默认值不变，详见[逐轮报告](vue-task-completeness-20261228.md)。

36 家两次、40 和 45 家各一次通过文件和浏览器验收。48 家连续四次审查 PASS，独立检查仍发现 4 家漏改，三次修复后明确失败，浏览器确认剩 4 家。原有 QUALITY_REVIEW_FAILED 不能区分两种原因。212 次请求有 211 份用量记录。未覆盖通用业务语义或线上恢复。下一轮优先以 48 家为对照，单独比较预留交验与修复轮次的影响，验证独立诊断，不直接改默认参数。自然审查拒绝后的普通修复可达性、持久化恢复和复杂联动仍待验。

Maven 指定 InternalAiToolContractTest、InternalAiToolsControllerTest、VueSourceSnapshotReaderTest 共 60 项通过。核心环境 pytest 展开 test_vue*.py、test_tool_contract.py、test_spring_tools*.py，1284 通过、2 跳过、2 警告。隔离 8124 已关闭。A 未总验收，B/C 未开启。

## 2026-12-29 批量目标摘要

PR #5 回归成功，已合并并核对本地和远端 dev@6ba6ed2。新分支 codex/vue-snapshot-evidence 基于该提交。新增非模型内部工具 vue_target_digests，仅由隔离实验显式调用。两轮 36 家均在 69 次发现两处遗漏，73 次补齐并通过浏览器。每轮额外网关请求 68 → 3，文件读取仍为 68。82 次模型请求共 511866 Token，详见[批量核验实测](vue-task-completeness-20261228.md)。

Java 首次测试缺 List 引用，修正后离线 Surefire 依赖不齐，联网补齐后两个旧用例清理悬空链接报错。改为先清理测试链接，再运行 Maven test 指定 InternalAiToolContractTest、InternalAiToolsControllerTest、VueSourceSnapshotReaderTest，59 项通过。核心环境 pytest 展开 test_vue*.py、test_tool_contract.py、test_spring_tools*.py，1246 通过、2 跳过、2 警告。未跑全仓。下一步验证普通需求如何取得可核验目标、自然审查拒绝后的普通修复可达性，保留取消与持久化恢复、多处联动和参数矩阵待验。阶段 A 未总验收。

## 2026-12-29 精确目标核验实验

codex/vue-target-evidence 基于 02ee36e。两次 36 家实验都在第 69 次审查 PASS 后确认 2 家未改，普通修复后 73 次交验、逐文件及浏览器通过。倒序对照自然拒绝后走托管修复。4 家原本达标对照零写入。4 次主图共 130 次真实调用、783021 Token。每个长链精确核验额外读取 68 次，尚无自由文本可信清单来源。实验数据、失败与限制见[实测记录](vue-task-completeness-20261228.md)。未改生产行为。

完整 uv sync 已退出成功，服务和本轮验证仍用独立核心环境。ai-service 下 PowerShell 先用 Get-ChildItem 展开 tests/test_vue*.py，再用核心环境 python -m pytest 运行，1182 通过、2 跳过、2 警告。直接将通配符传给 Windows pytest 未收集测试。覆盖截断、误写、多处替换、只读依赖、无需修改、取消后重试，不证明 PostgreSQL 恢复。阶段 A 未总验收。

## 2026-12-28 换机与长链路交验

从 dev@63adaf8 建 codex/vue-task-completeness，前端 dev@0358446。先用模拟模型、网关和固定放行审查跑真实主图，保留 80 工具、每批 2、预留 12、三次修复。26、34 家全部修改，35、36 家均在 68 次交验，分别漏 1、2 家仍 completed。另在 36 家前增加一次只读依赖，完整批次从 67 跨到 69，漏 2 家仍 completed。模拟快照只含前 24 个模块。五个离线回放通过，仅证明流程可发生误报。五个既有测试文件共 283 项通过。

本机 MySQL 8.4、PostgreSQL 16 容器、已有 Redis、Spring、Python checkpoint 和前端均已连通。Python 使用锁定依赖的生成环境，完整 Torch 和独立 Chromium 下载尚未完成，实测使用系统 Chrome。客服 RAG、外部追踪未启用。见[本轮实测表及命令](vue-task-completeness-20261228.md)。

真实主图 21 次，752 次模型调用，4,888,753 Token。10 次 completed 中 5 次漏改。36 家先只读 App.vue 再两两读写，69 次预留交验，构建与审查均通过，仍漏最后两家，浏览器证实。40、45 家无 JSON 输出约束组也分别漏 5、6 家。注入审查问题出现截断或计划无效。仅实验中以夹具清单在真实 PASS 后另做完成性检查，普通修复组有一次审核不可用，另两次均在 69 次后只补读写两个缺失目标，73 次重新构建复审和浏览器通过。未接入生产，不证明自然拒绝或通用目标识别。未改默认预算、预留、批次及公共协议。

工作集本地输入超限回退修复了默认窗口下 13 个原失败用例。ai-service 下执行 python -m pytest tests -k 'vue or verification or generation_workflow or test_openai_compatible'，最终 1440 通过、7 跳过、2465 未选，compileall 和 uv lock --check 通过。未跑全库门禁。下一轮先覆盖清单外目标、错误写入及真实无需修改请求，保留所有失败现场，再做预算矩阵。

## 2026-12-28 书店格式纠偏及共享预算

从 9a5eb07 建 codex/vue-edit-format。cc6c2e5 只对正式已有修改收窄无效输出后的批次并替换模型纠偏，5d17ab5 共享工具默认与上限改 80，本机配置同步。保留普通每批 2、下一修复预留 12 和三次修复。搜索原版 1/6，最终配置搜索、排序各 3/3 通过浏览器。26 文件在原额度两次均漏 2 个，28 文件漏 4 个，仍通过构建和审查。80 组均改全。定向格式仍可能失败，扩大额度只推迟交验。两次自然托管修复，普通修复待补。64 次主图、897 模型、5211671 Token，质量门禁 147/85/29、扩展 1409 通过。[对照、失败、边界和下一步](vue-edit-format-budget-20261228.md)。PR #3 目标 dev，未合并，最新 CI 以远端为准。

## 2026-12-28 关联读取容量对照

从 3a4fac0 建 codex/vue-history-capacity，8ffa8ed 只将已有 Vue 普通修改中可选的关联完整读取总上限放至 32 KiB。实际窗口、24 KiB 基础限制、60 工具、每批 2、预留 12、三次修复不变。五档模拟库存精确完成 0/16→16/16，真实 Spring 库存构建两边各 2/2，浏览器达标 0/2→2/2。写后固定现场补读 7→0 但 Token 增加。默认 65536 窗口仍可超限，未见共享额度触顶。书店首次浏览器通过，搜索修改格式失败；普通与托管注入反馈复验通过，首次托管环境失败保留。独立不限账本共 909 次。质量门禁 147/85/29，扩展 1225 通过。详见[分母、成本、负例及复现入口](vue-history-capacity-20261228.md)。PR #3 目标 dev，保持未合并，本轮 CI 以远端提交为准。

## 范围已经确定

以下内容排除在整条路线之外，不作为后续待办或验收条件。

- Vue 不可变版本构建、失败回滚、版本发布竞态治理。
- 新增或扩展工作流断点恢复功能。
- 增加正式修复次数（仍最多 3 次）。
- 大规模重写 LangGraph、引入更多 Agent、全项目一次性严格类型化。

保留现有普通 Vue 构建和组件检查，允许使用其结果衡量首次生成质量。保持已有检查点兼容行为。四个治理阶段不调整生成策略、提示词或模型参数，不改变对外 API、SSE、内部 NDJSON 和 Spring 文件权限边界。默认共享 60 次工具、最多 3 次正式修复，Vue 工具历史上限 24 KiB。以上是当前基线。2026-12-28 用户补充授权覆盖此前固定工具预算和上下文总量的限制，允许对照调整工具额度、历史容量、上下文及相关阈值。只有真实对照确认生成效果更好才改变默认值，不能降低验收标准。

## 为什么从类型检查开始

以下均为起始基线的历史证据，后续需按实际代码复核。

- `ebc1790..ca9ccd0` 非合并提交中有 16 条 `fix(ai)`，其中 12 条涉及 [vue_tool_loop.py](../ai-service/src/ai_service/orchestration/vue_tool_loop.py)。次数表示变更集中度，不能当作独立故障数。
- 基线 AST 比对显示 `VueLoopProgress` 声明 42 个必填键，`initial_progress()` 直接返回 32 个。部分键由 [Vue 子图](../ai-service/src/ai_service/orchestration/subgraphs/vue.py) 按阶段补充。先核对每个键的赋值与读取，再区分必填、阶段可选和历史兼容，尚无证据证明这已触发运行时异常。
- [历史失败定位](vue-generation-failure-diagnosis-20261130.md) 记录过一次 60 读、0 写、56 次重复，以及另一次成功但使用 57/60 次工具。不同轨迹不能直接比较，也不能据此认定当前失败率。

## 四阶段执行清单

勾选表示已验证。进行中、受阻及部分通过的事项保持未勾选，在页首和轮次记录说明。每个阶段最后一项为验收点。

### 1. 建立 Python 质量基础

- [x] **1.1** 核对 [pyproject.toml](../ai-service/pyproject.toml)、锁文件和现有检查命令。先记录工具版本、扫描范围、错误类别及数量，区分旧问题和新增问题。未安装的工具先记录现状，在 1.2 配置后、修复前补齐扫描。
- [x] **1.2** 分批引入 Pyright、Ruff 检查和格式检查、pytest-cov，配置轻量 pre-commit。优先检查 `vue_tool_loop.py`、`subgraphs/vue.py`、`subgraphs/schemas.py`、`vue_context.py`、`vue_read_stall.py`。只处理涉及范围，避免全仓格式化。
- [x] **1.3** 先解决初始化返回类型与实际字段不一致，补充初始化变体测试。禁止整体改成可选、扩大 Any 或批量忽略错误来消除告警。
- [x] **1.4 验收** 记录可重复执行的命令、前后差异和剩余问题。目标模块无新增类型或规范错误，初始化专项通过，开发依赖及锁文件一致，更新 [AI 服务说明](../ai-service/README.md)。

### 2. 规范 AI 工作流状态

- [x] **2.1** 列出首次生成、已有应用修改、普通修复、托管修复四条路径的字段归属、默认值、读写位置、阶段切换与退出条件。
- [x] **2.2** 用 TypedDict、Literal 等收窄内部状态和工具结果。保留外部输入运行时校验，明确非法响应、空值和未知字段的处理。
- [x] **2.3** 按风险逐步提取预算、读取可见性、交验判断等纯函数。先用特征测试固定原行为，保留现有状态存储格式、私有字段边界和取消传播。
- [x] **2.4 验收** 四条路径均有状态转换测试。验证阶段反馈隔离、预算不重置、完整批次结束才交验、交验不等于成功。对照改动前后相同输入的工具序列和终态。

### 3. 固化历史 Bug 回归

- [x] **3.1** 将下表每个编号映射到实际测试文件和函数，记录覆盖、缺口及最近结果。优先查找已有测试，避免重复建设。
- [x] **3.2** 缺失场景用 Fake Model、固定工具返回值或跨服务契约夹具补齐。对新发现的缺陷，先记录失败复现再修复。已修复的历史问题可用反例验证断言有效性。
- [x] **3.3 验收** R01–R14 逐项有通过证据，关键跳过项明确列出并补验。R15 在此阶段定义固定页面和可观察的预期，浏览器执行归入 C，不能提前记为交互通过。

对应 [pytest 清单](../ai-service/tests/vue-regressions.txt) 的行号为 R01–04 各 1–4 行、R05 第 5–7 行、R06–09 各 8–11 行、R10 第 12–15 行、R13 第 16–18 行、R14 第 19 行。在 ai-service 执行 `uv run --frozen pytest '@tests/vue-regressions.txt'`，每行一个完整函数名，清单不支持注释。

| 编号 | 必须区分或阻止的场景 | 相关测试及待执行夹具 |
|---|---|---|
| R01–R03 | 01 可见重复读，02 省略后补读，03 持续只读无写入 | `test_vue_visibility.py`、`test_vue_edit_prewrite_handoff.py`、`test_vue_repair_read_stall.py` |
| R04–R05 | 04 修复误入首次规划，05 阶段切换重置共享预算 | `test_vue_repair_phase.py`、`test_vue_repair_budget_yield.py` |
| R06–R08 | 06 非法 JSON 执行工具，07 审查字段超长，08 修复计划越界 | `test_tool_contract.py`、Reviewer 适配器测试、`test_vue_repair_workset.py` |
| R09–R10 | 09 预检失败仍部分写入，10 预算估计和最终发送不一致 | `test_vue_managed_patch.py`、`test_vue_context.py` |
| R11 | 必填属性遗漏 | VueComponentContractCheckTest.realNodeAndInstalledCompilerRejectThenAcceptHandwrittenComponents |
| R12 | 事件名称与参数错接，区分硬错误和审查建议 | VueEventCheckTest.parsesStrictFailureAndNonBlockingAdvisories、payloadAdvisoryRemainsSuccessfulAndProjectsOnlyFixedEvidence，另跑 scripts/tests/vue-event-*.test.cjs |
| R13–R14 | 13 配图意图误判，14 需求整理覆盖原文 | `test_vue_image_policy.py`、generation preparation 相关测试 |
| R15 | 构建及审查通过但筛选没有改变列表 | C 阶段待执行。固定订单页初始 A 已付、B 待付、C 已付，点“已付”仅显示 A、C，切回“全部”恢复 A、B、C。只变按钮颜色的反例须失败。 |

### 4. 建立统一自动化门禁

- [x] **4.1** 提供统一的本地检查入口，复用前三阶段命令，区分快速离线检查和依赖集成测试。按变更范围加入 Java 编译、JUnit、Spring/Python 契约及适用的前端检查。
- [x] **4.2** 配置 GitHub Actions。PR 执行静态检查和核心回归，依赖 Node、数据库或其他服务的任务显式声明环境和跳过原因。普通 CI 不访问真实模型或个人配置。
- [x] **4.3** 用可控反例验证类型错误、协议错误或回归失败会导致非零退出。记录如何本地复现、如何查看失败项，补充协作规范。
- [x] **4.4 验收** 本地入口通过，失败路径确实拦截，核实 CI 运行结果及关键测试执行情况。没有远端运行证据时明确标为待验证，未经授权不推送或创建 PR。

## 四阶段验收后再优化 AI 生成效果

使用固定样本，除当轮实验变量外保持模型配置与预算相同，分别统计首次生成、已有修改、普通修复和托管修复。记录样本量、失败数和未测项。真实模型调用遵守仓库验收规则和用户授权额度，不沿用历史授权。

- [x] **A 降低重复读取** 已按路径记录总工具数、首次写入前调用、可见重复和省略补读，核对[历史投影对照](vue-history-capacity-20261228.md)与[预算、失败及成本](vue-format-comparison-20261229.md)。未证明所有请求均能降本。
- [x] **B 提高首次生成成功率** 依次核对文件规划、依赖、导出、Props、Emits 和共享数据结构。分别记录首建通过数、无需修复即成功数、总请求数及修复次数。
- [ ] **C 验证实际功能** 用 Playwright 固化 R15，再覆盖搜索、删除、表单、导航、统计和移动端。按实际可见结果断言，记录失败样本。HTTP 200、构建通过或 Reviewer PASS 均不足以证明交互正确。

### A 的首轮离线基线（2026-12-28）

在 ai-service 下用 pytest 加 `--log-cli-level=INFO` 跑下表函数。共 6 个参数化用例，包含同一输入的两种执行方式。各行是不同压力场景，按阶段计数，不能汇总为业务成功率或直接横向比较。固定模型不响应新提示，后续对照必须保持同一配置。

| 路径与 tests 下的入口 | 阶段工具数 / 首写前工具数 | 可见重复 / 省略补读 | 观察结果 |
|---|---|---|---|
| 首建 test_vue_initial_handoff.py 的 test_complete_batches_and_private_checkpoint_yield_after_four_visible_reads | 6 / 0 | 4 / 0 | 2 写 4 读，已写依赖可见，触发首次交验 |
| 已有修改 test_vue_edit_prewrite_handoff.py 的 test_alternating_budget_omissions_warn_then_write_or_handoff | 6 / 无写入 | 0 / 4 | 第 4 读提醒、第 6 读交验。新增另一条固定响应分支模拟第 5 次工具改当前文件，写后无临时反馈 |
| 普通修复 test_vue_repair_budget_yield.py 的 test_new_files_interleaved_with_reads_yield_to_real_validation | 每轮 7 / 0 | 首轮 0 / 0，失败分支第二轮 0 / 6 | 每轮 1 写 6 读，构建结果由夹具控制 |
| 托管修复 test_vue_managed_patch.py 的 test_managed_two_model_turns_four_tools_and_no_public_private_state | 4 / 2 | 该路径未输出对应计数 | 两个不同文件先读后改，共享计数 7→11 |

用已有修改夹具的内容和简化工具 ID 重算双层 JSON 大小，单份 15,169 字节，两份 30,338 字节，超出 24,576 字节。调整文件顺序无法同时保留两份。现有通用提醒已要求缩小工作集，后续重点验证能否在证据足够时先改一个可独立完成的目标，禁止依据省略内容猜写。

### A 的合成文件真实模型对照（2026-12-28）

本轮用户允许最多 100 次，仓库有限代理单账本最高 60 次。实际 60/60 预占，60 份响应可解析，无新账本、无额外额度。代理已关闭。仅发送合成数据和正常模型指令，未执行返回工具。忽略目录 `tmp/quality-ab-20261228/` 保存本机 ledger.json、paired*.py 和 scores*.jsonl，不入库，不将历史授权带入下一轮。

对照使用真实生成适配器。模拟 App、Card 各读两次，最后只有 Card 全文可见。分别要求改两处、只改 Card、只改 App。比较通用提醒和两个候选（分文件处理、强调完整可见即已读取并优先精确修改）。相同组内仅替换提醒，轮换顺序。下表统计首个工具为 file_modify 且可在内存中唯一替换为预期目标的响应。只改 App 时补读必要，不能判成无效循环。

| 请求序号 | 样本 | 通用提醒 | 候选 |
|---|---|---|---|
| 1–12 | 简化上下文，未点名路径，分文件提示 | 0/6 | 0/6 |
| 13–24 | 同一输入，精确修改提示 | 0/6 | 0/6 |
| 25–30 | 探索样本，点名路径并额外重复需求字段 | 1/3 | 2/3 |
| 31–48 | 按工作流字段组织，显式路径 | 6/9 | 6/9 |
| 49–60 | 按工作流字段组织，未点名路径 | 0/6 | 0/6 |

实际字段两组的 15 对请求均给出相同工具序列。差异只出现于额外重复需求的探索样本。未采用候选提示或新状态字段，保留原策略。不同组还存在入口文件引用、字段布局等差异，不能归因于路径文字。下一轮用相同页面、相同字段、不同路径信息做离线多轮对照，分别统计首次有效写入之前的重复读取、必要依赖读取、错误目标和总工具数。没有成本与正确性证据前不勾选 A。

### A 的多轮离线回放（2026-12-28）

在 ai-service 执行 `uv run pytest tests/test_vue_edit_prewrite_handoff.py -k alternating`。同一对合成文件前四次按首页、卡片交替读取，包含两次省略补读，零可见重读。第 4 读后只有卡片完整可见。下表按实际网关调用顺序统计。

| 固定目标 | 用例数 | 首写前读取 | 提醒后补读 | 总工具数 |
|---|---:|---:|---:|---:|
| 卡片，点名和不点名路径 | 2 | 4 | 0 | 5 |
| 首页，点名和不点名路径 | 2 | 5 | 1 次必要补读 | 6 |
| 持续交替读取 | 1 | 无写入 | 2 次后交验 | 6 |

四个写入用例都校验了写前可见路径及网关目标，未写错文件。目标由夹具指定，网关模拟写入，不评价模型识别路径的能力或实际页面。只按总工具数会把后两种结果混为一类，后续需同时核对写入及其目标。

## 每轮自动回写规则

由执行本路线的 Agent 在结束本轮工作前主动回写，无需用户再次提醒。这里的“一轮”指一次项目优化任务，不是平台每次生成应用。无需后台定时任务。

1. 开始时按页首找到首个未完成项，确认上轮证据和当前代码一致。出现矛盾时先复核并纠正进度。
2. 结束前更新页首日期、当前进度、下一项、阻塞与剩余工作，勾选已验证条目。失败、部分完成或被阻塞时也要追加记录，写清继续工作的具体入口。
3. 在下方追加一条轮次记录，保留旧记录。记录分支和起始提交，已知的实现提交可附哈希，无需预填本次文档提交自身哈希。附实际命令、结果、跳过原因和未测风险，禁止写入密钥、用户源码及完整日志。
4. 按仓库规则将本页与本轮相关变更一并提交。涉及真实验收时同步对应专项交接并在本页链接。最终答复说明已完成项、剩余项和下轮建议。若用户要求只读或无法写入，改在答复中说明待回写内容。

每轮按问题分别记录，不能只列提交、修改文件或测试数量。一次验收若包含多轮自动修复，在专项文档中逐轮列明以下三项，并在本页链接。失败、撤回或受阻也要写，缺少证据时明确标为未知。

| 必答项 | 记录内容 |
|---|---|
| 为什么修复 | 预期行为、实际现象、影响、触发条件和证据。区分已确认原因和待验证推测。 |
| 怎么解决 | 本轮改了什么、在哪个环节生效、为什么能解决上述问题、保留哪些限制。若上轮未解决，说明这次依据什么改变做法。 |
| 如何验证 | 同条件修复前后结果、复现命令或样本标识、失败与未测项。仍有遗漏时写清下一轮要解决什么。 |

### 2026-12-29 交接规则更新

`codex/vue-final-repair-evaluation` 起点 `f9ba019`。旧交接仍把已复现的问题列为第一项，且原规则未要求解释修复原因和处理方法。新增当前交接入口、逐轮必答项及[三轮实测示例](phase-a-agent-handoff-20261229.md)。已核对分支、历史提交和 ready80 工具记录。本次只改文档，未重跑模型或测试。

### 轮次记录模板

| 日期 / 分支 / 起始提交 | 事项与状态 | 为什么修复、怎么解决（逐轮附证据） | 如何验证（命令、结果与限制） | 下一项及剩余风险 |
|---|---|---|---|---|
| 2026-12-28 / `codex/ai-quality-handoff` / `ca9ccd0` | 交接初始化完成 | 长对话换会话易遗漏进度，建立本页和 AGENTS.md 入口 | 仅文档检查，未运行应用或业务测试 | 1.1 核对工具及扫描范围。四阶段和 A–C 均待实施 |
| 2026-12-28 / `codex/ai-quality-foundation` / `ba6fa30` | 1.1–1.4 已验收 | Python 3.12.14，uv 0.12.16。首批 5 模块 Pyright 1.1.414 basic 从 49（41 个可选键、4 参数、2 返回、1 调用、1 属性）降至 0。Ruff 0.17.8 E731 从 1 降至 0，4 个格式差异已消除，格式化前后 AST 相同。初始化测试先失败 1 项再通过 7 项。 | `uv lock --check`、README 静态命令及两个 pre-commit 钩子通过。pytest 的 test_vue*、test_subgraphs、test_tool_contract 共 1188 通过、2 跳过。按模块名收集覆盖率曾触发 NumPy 重复导入，改用源目录。 | 下一项 2.1。未安装本机 Git 钩子，未运行真实模型。 |
| 2026-12-28 / `codex/ai-quality-foundation` / `0f69be5` | 2.1–2.4 已验收 | 四路径见 AI 服务 README。限定下一步、批次工具和新历史结构，提取写后额度原因，保留原判断顺序。 | 同组 pytest 用例改前 1188、改后 1194 通过，均跳过 2 个 PostgreSQL 用例。首次生成、已有修改、普通和托管修复沿用工具序列、终态和预算断言，新增 6 个额度优先级用例。Pyright、Ruff 通过。 | 3.1 逐条对应历史回归。仅覆盖固定输入。 |
| 2026-12-28 / `codex/ai-quality-foundation` / `70bf71f` | 3.1–3.3 已验收 | 复用 19 个 Python 节点，R15 仅定义夹具。前端现有编译器无法加载，独立锁定 @vue/compiler-sfc 3.5.18 后两项 Java 集成由失败转通过。 | pytest 清单 55 通过，Node 三套 85 通过，Maven 组件、事件及两套工具契约 29 通过无跳过。两项 PostgreSQL 事务回滚用例单独通过。阶段 1 启动的全量覆盖率运行 3826 通过、30 跳过、2 条依赖警告，不含阶段 2 新增用例。 | 4.1 固定入口，真实模型和浏览器未测。 |
| 2026-12-28 / `codex/ai-quality-foundation` / `2345420` | 4.1–4.3 完成 | 增加统一脚本及 PR 工作流，跳过关键用例返回失败。 | 干净索引副本运行 `python scripts/quality/check.py`，124 Python、85 Node、29 Java 通过。仅在临时副本制造格式错误、类型错误及断言失败，三次均非零退出。 | 4.4 需远端结果。 |
| 2026-12-28 / `codex/ai-quality-foundation` / `a85ab78` | 4.4 已验收，A 基线完成 | [远端运行 52217220890](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52217220890) 的 Python、Java/Node 两步均成功。 | 四路径固定模型专项 6 通过，见上方基线。 | 只验证触发机制，不能据此推算真实用户成功率。 |
| 2026-12-28 / `codex/ai-quality-foundation` / `bac5444` | A 部分完成 | 60 次合成模型对照未复现稳定改善。撤回实验改动，只保留双路径回归。 | 本地统一入口 125 Python、85 Node、29 Java 全部通过。[上一版 CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52218032221) 成功。 | A 仍需多轮证据。B、C 未启动。 |
| 2026-12-28 / `codex/ai-read-replay` / `58533ac` | A 离线回放 5 项通过 | 依赖尚未合并的治理分支，测试随 PR #3 向 dev 提交。区分可见目标、被省略目标、无写交验。 | `python scripts/quality/check.py` 通过 128 Python、85 Node、29 Java。基线 [58533ac CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52219556515) 成功。 | 未新增真实调用，未验证自主定位和多轮收敛。 |
| 2026-12-28 / `codex/vue-target-localization` / `359d03a` | A 部分完成，`e46ed97` | 原双改、依赖即使点名路径也交替补读。先补失败回归，再为超限静态标题加可撤回线索。32 项精确完成 16→32，补读 84→44，写后 4→15。全轮 454 次预占，含中间异常，见[专项数据和失败记录](vue-heading-localization-20261228.md)。 | `python scripts/quality/check.py` 通过 Python 137、Node 85、Java 29。AI_SERVICE_POSTGRES_INTEGRATION=true 下 pytest 的 test_vue*、test_subgraphs、test_tool_contract 共 1209 通过。基线 PR #3 regression 成功，本轮随 PR #3 提交，远端 CI 待核实。 | 检查写后额外读，隔离 MySQL 联调，补四路径真实证据。合成 Vite 构建未覆盖浏览器或正式修复。 |
| 2026-12-28 / `codex/vue-target-localization` / `ce59611` | A 同并发补充对照 | [专项补充](vue-heading-localization-20261228.md)复用新版和日程组，补齐基线并发 2。完成 15→32，省略补读 80→44，其中写后 1→15。新版 8 次为第二目标，7 次在预期修改完成后。累计耗时 94.93→107.81 秒。 | [ce59611 CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52234080139) 成功。全轮最终 553 次预占，552 份用量。两批异常单列，重启沿用账本。本次仅文档，随 PR #3 更新。 | 从 tmp/localize-a/balancedafter.py 继续。全部替换后另有 19 次读取新版，不应计为同内容重复。剩余三路径真实效果及应用联调未测。 |
| 2026-12-28 / `codex/vue-postwrite-evidence` / `91a7355` | A 仍在进行，`c4c304d` | 上轮 7 次中 2 次同批、5 次后续。提示候选撤回。减少历史指纹计算，新增 7 项回归。真实复测 32→31，省略补读 41→46，不能宣称模型稳定改善。真实 Spring 首建两次通过，等待空闲后双改通过，修复两路各两个合成样本通过。 | [专项记录、临时设施和 707 次预占](vue-postwrite-evidence-20261228.md)。统一门禁 144+85+29 通过，含 PG 扩展回归 1216 通过。基线 [CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52234688725) 成功，本轮随 PR #3 推送后核对。 | tmp/localize-a/scanwarm.jsonl 的 case 3 未点名失败。普通及托管修复未做真实 Spring 全链路，B、C 保持待办。 |
| 2026-12-28 / `codex/vue-dependency-replay` / `66eddc1` | A 部分完成，`e79ca5c` | 同输入依赖题 20/24→24/24，末尾移位候选 2/12 撤回。写前提醒区分引用与待改全文。预读 48 项完成 41→48，写前省略 139→130，写后 6→11，总 Token 上升。独立公告栏无预读两组各 8/8，未触发提示。 | [专项数据、422 次预占及三项新增回归](vue-dependency-replay-20261228.md)。本地门禁 147+85+29、含 PG 扩展 1219 通过。基线 [CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52239392823) 成功。实现已推 PR #3，目标 dev，未合并。[实现 CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52243034053) 运行中。 | 从 tmp/localize-a/dnewwarmfresh.jsonl 第 6 行复验写后补读。加入非标题和真实体积组件，同成功样本成本仍需降低。未测正式 Spring 普通及托管修复全链路或浏览器。 |
| 2026-12-28 / `codex/vue-budget-handoff` / `7fcc12c` | A 授权和顺序更新 | [下一轮交接](vue-budget-next-agent-20261228.md)。允许经实验证明有效后修改阈值。本次仅整理文档，未改配置、未调用模型或重跑测试。 | 上轮[实现 CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52243034053)及[文档 CI](https://github.com/Salvation0410/VibeForge-backend/actions/runs/52243366192)均成功，PR #3 未合并。 | 先复核实际配置并比较 24/32/48 KiB。保留[写后 5 次补读](vue-dependency-replay-20261228.md)作为实验样本。 |
| 2026-12-29 / codex/vue-format-comparison / 3312596 | A 恢复夹具 | [两轮修正](vue-format-comparison-20261229.md)。固定快照导致复审无进展，改用变化夹具后 47 过 2 败。第二轮区分模型写入与平台快照并精确核对顺序。 | PostgreSQL 子图、末轮修复与无进展三套 pytest 49 通过，2 警告。 | 真实文件与模型恢复另验，未改生产恢复。 |
| 2026-12-29 / codex/vue-format-comparison / 3312596 | A 同版对照与恢复 | [分母、费用及逐轮原因](vue-format-comparison-20261229.md)。text 1/4、JSON 4/4，PG 真实主图首工具后重连通过。自由文本托管修复消费端覆盖，Chrome 通过但 0/4。两批次组均经两轮补改至 8/8。 | trial.ps1、trial2.ps1、system.cjs。批次 2→1，工具 20→21，跨阶段重读 3→4。 | 继续对照总量、预留和托管读取。 |
| 2026-12-29 / codex/vue-format-comparison / 62608a1 | A 预留与托管提示 | [逐轮证据](vue-format-comparison-20261229.md)。仅提总量 17 次完成，仅减预留 19 次完成。托管候选两组少读一次但 Token 增长，撤回。新增真实 PG 补写后断点，修正写后断言后正常、偏离两例通过。 | 统一门禁规范化临时路径后 161/85/29 通过。扩展初跑 174 项配置失败，保留离线占位后 1544 通过。 | 不改变默认阈值，补 100 次档。 |
| 2026-12-29 / codex/vue-format-comparison / f7c83fd | A 降低重复读取已验收 | [追加三组及总表](vue-format-comparison-20261229.md)。100 次档第 88 次漏一家，普通补写第 90 次通过。批次 3 两轮、预留 16 三轮托管补齐，保留 80/2/12。 | 20 工程 16 达标，3 格式失败、1 自由文本误报。370 次预占，1997779 Token，实付未知。扩展 1544 通过。 | B 待启动，C 未开始。默认 text 与自由文本误报仍有风险。 |

## 2026-12-29 · 阶段 B 开发组

`codex/vue-first-generation-quality` 起点 `github/dev@38366c3`，包含 PR #6。首建 text 5 题中 3 题因空正文或 JSON 前置说明等格式问题未进入构建。增加仅正式首建生效、默认关闭的供应商 JSON 对象模式，保留严格解析。新增测试改前 7 失败，改后 19 通过。同题有效对照首建 2/5 → 5/5，无修复成功 2/5 → 3/5，另两次账本写失败单列。对照审查截断 2 次，工具和 Token 增加。见[逐题记录](vue-first-generation-quality-20261229.md)。

## 2026-12-29 · B4 独立验收完成

实现与样本 `2f21dbb`，分支 `codex/vue-first-generation-quality`，起点 `github/dev@38366c3`。详见[首建逐题报告与证据](vue-first-generation-quality-20261229.md#b4-独立验收与结论)。五个新题分别首次运行，text 0/5，首建 JSON 4/5（首建、首审、无修复与实际完成均为此数）。前者 5 次格式失败，后者输入审核失败 1 次，补测首审截断不替换。23 次启动均无正式修复，256 次预占，已知 1902794 Token。经 Spring 逐一核对 180 个文件，12 个有 dist 的工程双宽度 Chrome 操作均通过，含 3 个审查截断的失败工程。博物馆 58 读中 49 次同内容重读，成本升高。未推广默认设置，未重启 A，未进入 C。

python scripts/quality/check.py 通过（Python 161、Node 85、Java 29），真实 PostgreSQL 扩展组 1563 通过。额外全量 pytest 首跑 3994 通过、11 跳过、2 失败，保留指定 TEMP/TMP、调整 pytest 夹具位置后单独复测 2 通过，原因及命令见专项记录。未测试生产 SSE 恢复、跨供应商一致性、超长组件或自然拒绝后的多轮修复。后续五个新题仅作回归。
