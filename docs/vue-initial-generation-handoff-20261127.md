# Vue 首次生成交验与窄屏规则交接（2026-11-27）

## 本轮结论

承接 `docs/vue-dependency-context-handoff-20261126.md` 的下一步，不重复旧轮验收。已实施首次生成的有限写后交验和窄屏收缩规则，并完成两份新应用的真实模型验收。**两份生成链路成功，不等于两份页面质量全部通过；样本20明确未通过页面验收。** 未手改生成工程掩盖缺陷。

当前工作树包含多轮既有未提交修改，本轮不提交、推送、合并或部署，不改独立前端仓库。历史Java改动仍保留，不能算成本轮新增修复或本轮Maven验收。

## 本轮实现与边界

### 首次生成完整可见重读交验

新增 `ai-service/src/ai_service/orchestration/vue_initial_handoff.py`，接入Vue子图、工具循环和最终模型消息可见性投影。仅正式 `vue_agent` 且原始 `currentArtifact.exists` 显式为false的新阶段启用；旧checkpoint缺字段、普通修改、repair、legacy不启用该策略。

- 非空filePlan的每条路径必须在本阶段明确成功写入；后续同身份写入/修改/删除先失效确认，只有明确成功写入才能重新确认。沿用点段、反斜杠、大小写及Windows尾点/空格身份规则。
- 图片就绪、repair_count为明确有效整数且仍有后续正式修复机会，无待写文件，在完整纯读取批次末，连续四次读取请求前最终消息中已完整可见且未变的内容，才交回原构建和Reviewer。实际工具仍执行且计预算，不跳过同批后续工具。
- 完整可见包含最终预算投影实际保留的依赖全文，省略文件不算。新信息、失败、未知、截断和非读取重置；同批写入使旧可见指纹失效。
- 私有确认和计数支持checkpoint恢复，不进入父图、Reviewer、公共事件；固定原因 `INITIAL_VISIBLE_READ_LIMIT` 沿原安全计数日志记录。首次读取统计采用相同身份归一化，避免App.vue大小写导致诊断误计；不改变旧修改/repair统计。
- 不新增模型调用、快照扫描、低预算首次交验或成功捷径；仍60工具、最多三次正式修复。省略源码反复补读不保证收敛。

新增31项首次交验测试，涵盖完整批次、失败失效、身份别名、checkpoint中途恢复、真实适配器最终消息可见性及父图仍执行构建/审查。**两个真实样本均未触发新交验，不能宣称真实降本或效率提升已证明。**

### 窄屏布局规则

`prompts/frontend_skills.py` 增加 `responsive-containment@1`，选择器版本4；要求授权范围内Grid/Flex子项可收缩、图表/表格局部滚动，并以根宽实测而非overflow字符串验收，不能用根overflow:hidden掩盖溢出。原文和结构化单属性范围优先，旧准备结果不追补规则，不作为视觉硬门禁。

新增68项规则及最终消息投影测试；精确更新原准备诊断/评估/策略测试的规则ID集合和数量，没有放宽断言。README、AGENTS已同步当前边界。

## 真实模型验收：独立有限账本

本轮仅新建两份应用，使用原中文电商后台需求，通过业务创建接口和SSE生成，不直接调用生成图替代业务入口。新有限账本 `tmp/vue-build-workset-20261124/round19-finite-20261127-ledger.json` 上限60，最终 **41/60**：应用创建共4次，生成SSE分别24和13次。发送前预占、失败计数等沿原代理；没有使用剩余额度开启第三份，也没有修改此前无限账本594次记录。

| 项目 | 样本19 | 样本20（最终代码） |
|---|---|---|
| appId | 483738623408623616 | 483743990788149248 |
| requestId | 66d06b86-f5dc-453d-8631-7484a6eb4d25 | 66404cac-6ce0-424e-9559-a45d56af02b3 |
| SSE耗时 | 82.813秒 | 65.969秒 |
| 终态 | done=1、error=0、SUCCEEDED | done=1、error=0、SUCCEEDED |
| 正式修复次数 | 0 | 1 |
| 模型工具 | 37：12写、25读 | 15：生成12写0读，修复2读1写 |
| 原构建/真实Reviewer | 首轮通过/PASS | 首轮必填props失败，修复后通过/PASS |
| 新首次交验 | 未触发，模型自行结束工具循环 | 未触发，生成没有读取 |

两份均通过Spring网关重新强制构建，源码快照各12文件、未截断；PG只读摘要关联app/request到finalize成功。成功SSE不携带requestId，运行器仍为 `latest-task-query-unverified`，ID由任务/PG/日志交叉关联，不能称由SSE直接取得。样本19早于读取统计归一化修正，不用其可见重读细分证明最终统计；总工具读写计数仍可观察。

### 浏览器实际结果

Edge桌面及390px窄屏截图均已实际查看，浏览器JSON和截图在忽略目录 `tmp/vue-build-workset-20261124/round19-*`、`round20-*`。

- 样本19：10个趋势值18200/21400/19800/25600/23100/28900/31200/27400/33800/36500，总计265900，06-01至06-10；8订单状态非空。订单号及客户搜索、状态select、详情打开/按钮关闭及遮罩关闭通过；**Escape关闭失败**。无重复ID、失效ARIA引用、NaN、控制台错误或未捕获异常。
- 样本20：7个趋势值8620/10240/9480/12650/11380/13920/12150，总计78440，06-14至06-20；12订单状态非空。已测订单号/客户搜索、select过滤、详情及按钮/Escape/遮罩关闭通过；首单688+300×2=1288与items数组一致，无NaN或运行错误。
- 根宽：两份390视口初始clientWidth为375（滚动条占用），局部滚动后根scrollWidth/clientWidth均390/390。样本19图表360/520且实际横向滚到160，表格358/720滚到362；样本20图表320/322滚到2，表格280/640滚到360。末个日期可见。这里只证明本次视口和DOM观测，不推广到全部设备或所有状态。
- **样本20页面验收失败**：两个“订单列表”标题、两个搜索框，重复ID `orders-title`、`order-search`，`orders-title`的ARIA引用不唯一。只测试了第一搜索框和select，不能称两套筛选状态已协调。

### 残留问题原因与下轮方案

样本20源码直接显示：`src/App.vue` 已持有标题、搜索/状态筛选和filteredOrders，同时 `src/components/OrderTable.vue` 再定义标题、搜索/状态筛选和自己的keyword/activeStatus，形成父子双重功能所有权、串联过滤及相同字面ID。上下文可见、构建通过与Reviewer PASS并未阻止这一组合缺陷。

现有有限重复ID扫描依赖 `staticBootstrap`；脚本在bootstrap缺失时直接返回空issues，且保守跳过事件/动态指令节点。样本20构建摘要报告锚点 `DYNAMIC_PAGE` 跳过，未阻断实际重复ID。不能将零issues解释为检查覆盖完整。下轮先用此只读快照建立可重现回归，核实具体跳过链路，再有限改进可确定同屏兄弟/组件的重复ID覆盖及跳过可观测性；动态、条件、循环、未知组件不得误升级为确定重复。

功能重复不宜仅凭同名标题或两个搜索框硬判（合理页面也可能重复）。建议生成与审查明确父子功能所有权，以源码证据核对筛选/搜索只由一处持有或显式受控同步；对样本20形成定向问题，经原有限修复再做正常模型验收，不手改工程，不扩大为通用语义/视觉保证。

另一待办是完整证据省略后反复补读：样本19仍有25次读取，新交验未触发。后续依据最终消息可见性和有界轨迹分析，不能直接扩大首次停止条件或增加预算。样本19Escape失败也须保留，不把Reviewer PASS写成键盘可用。

## 运维修复与保留事项

Docker Desktop最初无法启动，宿主日志显示运行态陈旧不可访问socket/reparse路径：先 `Docker/run/dockerInference`，随后 `docker-secrets-engine/engine.sock`。仅停止核实的Docker进程，将运行目录备份后重启，未删除卷、数据库或重置Docker配置。

本轮运行目录备份名：`%LOCALAPPDATA%/Docker/run-stale-backup-20261127-093141`、`run-stale-backup-20261127-094005`、`run-stale-backup-20261127-094235`，以及 `%LOCALAPPDATA%/docker-secrets-engine-stale-backup-20261127-094235`。其他既存备份不算本轮创建。原langgraph-postgres、milvus-standalone恢复healthy，milvus-etcd运行；原MySQL/Redis复用。无破坏性重建。

Spring复用现有私有配置自行启动，Python通过 `ai_service.server` 启动；验收后停止代理上游实例及代理，恢复Python正常上游，最终健康状态见同目录 `round20-final-health.json`。不复制样例覆盖.env，不打印session或令牌。RAG启动可能较慢，别把等待期间端口尚未监听等同checkpoint故障。

## 本轮测试证据

- 最终Python专项：**716 passed**，2 warnings，13.48秒；`tmp/vue-initial-targeted-final.log`。
- Node可信检查器：**110 passed，0 failed**；`tmp/vue-initial-node.log`。设置 `VUE_CHECK_COMPILER_ROOT=D:/VibeForge/yu-ai-code-mother-frontend` 复用现有解析器；未安装新依赖或改前端源码。
- compileall、uv lock --check通过；无依赖改动。本轮未运行Maven测试，不挪用历史Java结果。
- 最终稳定全量：**3322 passed、30 skipped、5 failed**，2 warnings，455.52秒；`tmp/vue-initial-python-full-final.log`。两项前轮已记录失败仍存在：`test_langsmith_tracing.py::test_graph_suppresses_callbacks_and_records_actual_terminal[failed-failed-2-0]`（终态计数3与期望2），`test_openai_compatible.py::test_vue_projection_respects_small_window_and_repair_artifact`（18k输入预算不足）。没有放宽生产预算或改旧断言掩盖失败。
- 全量另外三项失败为 `test_reranker.py` 的 `test_timeout_returns_promptly_but_holds_permit_until_gpu_work_finishes`、`test_spawn_worker_normal_result_and_unavailable_protocol`、`test_spawn_worker_timeout_shutdown_terminates_permanent_child`：分别在恢复调用超时和worker启动不可用处失败。同代码、同服务环境独立复跑三项 **3 passed**，23.63秒，`tmp/vue-initial-reranker-recheck.log`。这说明独立可通过，不足以证明全量竞争/时序根因已修复，**最终全量仍是5失败，不改写成2失败或全绿**；本轮不扩张修改客服reranker。
- 开发途中一次全量为避免磁盘代码切换主动停止，不是最终证据。git diff --check通过，仅既有LF/CRLF警告。

### 最终服务状态

`round20-final-health.json` 记录Python live/ready、Spring登录查询、样本19/20预览均200；18002代理停止，账本仍41。正常上游Python监听进程27876（启动包装进程20616），Spring监听3736。PID只是本次收尾观测，不可供下轮不核实就终止进程。Docker原PostgreSQL/Milvus为healthy、etcd运行；服务保持可用，不存在Python仍指向已停止代理的交付状态。

未测：全部筛选组合、第二套搜索/状态同步、全部订单详情、全部设备、部署封面、并发/取消及外部修改。不把有限快照、静态检查、规则投影或Reviewer PASS当作完整页面正确性证明。
