# Yu AI Service

`yu-ai-service` 是 yu-ai-code-mother 的 AI 执行服务，基于 Python 3.12、FastAPI、LangChain 和 LangGraph，负责代码生成、工具编排、质量审查与有限自动修复，也提供可选的知识库客服功能。

Spring 负责用户权限、业务数据库、项目文件、构建和发布。Python 通过内部工具网关使用这些能力，不直接连接业务 MySQL 或读写生成项目目录。完整平台的启动步骤见 [项目 README](../README.md)。

## 主要能力

- **三类生成**：单页 HTML、多文件网页、Vue 工程。
- **生成编排**：输入审核、需求整理、生成、验证、有限修复与发布。
- **流式输出**：通过 NDJSON 向 Spring 返回内容和进度，由 Spring 转换为前端 SSE。
- **请求状态**：支持协作式取消和可选的 PostgreSQL checkpoint。
- **知识库客服**：支持文档解析、向量索引、检索、重排及带来源的回答，默认关闭。

## 本地启动

### 1. 准备环境

需要 Python **3.12**、uv、可访问的 OpenAI 兼容模型服务，以及已配置的 Spring 后端。启用 checkpoint 时还需独立 PostgreSQL 数据库。

以下 PowerShell 命令均在 `ai-service/` 目录执行：

```powershell
uv sync --frozen --python 3.12
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

### 2. 配置模型与内部连接

编辑 `.env`，核对以下内容；示例中的密钥和令牌需要自行替换：

```dotenv
AI_SERVICE_MODEL_API_KEY=replace-with-provider-key
AI_SERVICE_MODEL_BASE_URL=https://api.deepseek.com/v1
AI_SERVICE_MODEL_NAME=deepseek-chat

AI_SERVICE_INTERNAL_BEARER_TOKEN=replace-with-shared-internal-token
AI_SERVICE_SPRING_GATEWAY_BASE_URL=http://localhost:8123/api/internal/ai-tools
AI_SERVICE_SPRING_GATEWAY_BEARER_TOKEN=replace-with-shared-internal-token
```

两个内部令牌必须与 Spring 的 `ai.token` 相同。Spring 默认通过 `AI_SERVICE_INTERNAL_BEARER_TOKEN` 环境变量读取该值；Spring 服务地址 `AI_SERVICE_URL` 默认为 `http://localhost:8000`。

Spring 不读取 Python 的 `.env`，两端需分别配置。样例默认使用宿主机直启地址 `localhost`；Docker 容器访问宿主机时，工具网关和 PostgreSQL 地址需改为 `host.docker.internal` 或实际服务地址。

从原项目迁移时，优先复用原项目的私有 `.env`，不要用 `.env.example` 覆盖有效配置。Spring 的私有 `application-local.yml` 复用原业务配置，去除旧 Java AI 框架配置，并将 `ai.token` 与原 Python 的两个内部令牌统一。修改后重启两端；IDE 的环境变量会覆盖文件中的同名配置。私有配置及备份均不提交 Git。

若 `/internal/v1/route` 返回 503，先检查模型凭据及输入审核失败原因：示例密钥会被供应商拒绝，这与 checkpoint 连接超时是两个独立问题。`/health/ready` 返回 200 仅证明就绪条件满足，不能证明模型凭据有效。PostgreSQL 超时应检查实际运行位置、主机地址和端口，不要通过关闭输入审核或 checkpoint 掩盖配置错误。

### 3. 选择是否启用 checkpoint

首次本地体验、不需要持久化工作流状态时，在 `.env` 中设置：

```dotenv
AI_SERVICE_CHECKPOINT_ENABLED=false
```

需要持久化时，先创建独立 PostgreSQL 角色和数据库，再配置：

```dotenv
AI_SERVICE_CHECKPOINT_ENABLED=true
AI_SERVICE_CHECKPOINT_POSTGRES_URL=postgresql://yu_ai_checkpoint:replace-with-password@localhost:5432/yu_ai_checkpoint
AI_SERVICE_CHECKPOINT_AUTO_SETUP=true
```

服务启动时会自动初始化所需表。若数据库由管理员预先初始化，可关闭 `AI_SERVICE_CHECKPOINT_AUTO_SETUP`；需要强制依赖 checkpoint 时，设置 `AI_SERVICE_CHECKPOINT_REQUIRED=true`。

### 4. 启动与检查

```powershell
uv run python -m ai_service.server
```

默认监听 `0.0.0.0:8000`。Windows 请使用上述入口，它已配置兼容异步 PostgreSQL 的事件循环。修改 `.env` 后需重启服务。

另开终端检查：

```powershell
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
```

`live` 检查进程存活，`ready` 检查 checkpoint 状态。关闭 checkpoint 时也可返回就绪；两者均不验证真实模型、Spring 工具或客服问答。启动 Spring 和前端后，通过实际生成应用验证完整链路。

## 常用配置

配置从当前工作目录的 `.env` 和进程环境变量读取，环境变量优先。下表为代码默认值，完整选项见 [.env.example](.env.example) 和 [config.py](src/ai_service/config.py)。

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `AI_SERVICE_MODEL_MAX_TOKENS` | `8192` | 路由、质量审查、客服等普通模型调用的输出额度 |
| `AI_SERVICE_GENERATION_MAX_TOKENS` | `40960` | HTML/MULTI_FILE/VUE_PROJECT 生成与修复输出额度，含静态文本流 |
| `AI_SERVICE_MODEL_CONTEXT_WINDOW_TOKENS` | `65536` | 上下文窗口，需匹配供应商能力 |
| `AI_SERVICE_INPUT_REVIEW_ENABLED` | `true` | 输入语义审核 |
| `AI_SERVICE_PROMPT_REWRITE_ENABLED` | `true` | 辅助整理需求，保留原始输入 |
| `AI_SERVICE_FRONTEND_SKILLS_ENABLED` | `true` | 内置前端生成规则 |
| `AI_SERVICE_MAX_REPAIR_ATTEMPTS` | `3` | 最大自动修复次数 |
| `AI_SERVICE_VUE_MAX_TOOL_CALLS` | `60` | Vue 生成与修复共用的工具总额度 |
| `AI_SERVICE_MULTI_AGENT_REVIEW_ENABLED` | `false` | Vue 多角色审查 |
| `AI_SERVICE_CHECKPOINT_ENABLED` | `true` | 工作流状态持久化 |
| `AI_SERVICE_CHECKPOINT_REQUIRED` | `false` | checkpoint 不可用时是否阻止执行 |
| `AI_SERVICE_CHECKPOINT_AUTO_SETUP` | `true` | 启动时初始化 checkpoint 表 |
| `AI_SERVICE_CUSTOMER_SERVICE_RAG_ENABLED` | `false` | 知识库客服 |
| `LANGSMITH_TRACING` | `false` | 可选的脱敏旁路追踪 |

## Vue 修复与验证诊断

正式逐项修复的计划拒绝保持原公开错误码及每阶段两次共享格式纠偏。内部新增16种固定计划拒绝原因，并为连续纯读后须写入单列 `WRITE_REQUIRED_AFTER_READS`；每次拒绝只记录原因、布尔状态和有界计数，不保存路径、工具参数、源码或Reviewer正文。终止时可在既有repair/ERROR历史中保存严格白名单的 `planRejection`，沿原双重投影、36项及TTL，不增加数据库schema。最后拒绝现场保留在Vue子图私有进度，接受响应即清除、新阶段重置、恢复保留，不传模型或公共事件；最终失败现场直接随受控异常保存，避免失败节点未返回时丢失。观察/保存故障不替换原业务错误，取消传播；旧记录不补造原因，因此不能据新分类还原历史两次PLAN_INVALID的具体分支。

“未成功写入就切换活动工作集”使用定向固定反馈：下一轮省略repairPlan和completedIssueIndex，在repairWork.activePlan.files内继续必要读取及最小有效写入。活动计划持续生效，普通后续轮次无需重报；不得用无效写入换取换集资格。TOOL_OUTSIDE_WORKSET也使用定向固定反馈：仅按已接受活动工作集的成功写入状态选择文本，明确allowedFiles是建计划候选清单、工具只能操作activePlan.files。写前沿用原计划完成必要读写；写后可按原协议单独声明当前项待验证，或显式为同一问题换集且同批工具须匹配新计划。被拒响应中的新计划不能重置判断依据，反馈不回显路径、参数或源码。其他拒绝沿原通用反馈，计划比较和全部门禁不变，仍只共享两次格式纠偏；提示不保证真实模型收敛。

生成/修复通过请求级参数覆盖输出额度，不改变共享模型客户端的普通额度；输入审核固定 1024，辅助重写沿用独立配置。配置与每次完整消息预算检查均预留对应输出额度。默认上下文仍为 65536、协议预留 4096，因此生成消息的保守输入空间为 20480；本地扩容值不是默认。供应商必须支持 40960，不自动降额或切模型，24 KiB 工具历史限制不变。

正式修复在阶段已成功写入、无待写文件且配图满足的完整批次末判断预算：若仍有后续修复机会，剩余共享工具不多于 12 时以 `NEXT_REPAIR_RESERVE` 交回验证；末轮沿用不多于 4 的 `LOW_TOOL_BUDGET`。不截断同批工具，跨过阈值时可能少于 12；旧状态缺少轮次按末轮处理。总额度为60、默认修复三次，不保证下一轮额度足够，也可能提前消耗一次验证机会。

正式已有Vue应用的普通修改（vue_agent且原始currentArtifact.exists显式为true）也复用成功写入后的预算交验：连续三个完整成功纯读批次，或剩余共享工具达到原12次下一修复预留阈值时，在同批工具全部执行、无待写文件且配图满足后交回构建与审查；无后续修复机会或旧状态缺轮次用4次。原始基线不会因本次写入改变，首次生成及legacy入口不启用。复用阶段私有成功写入标记和批次计数，恢复保留、旧字段保守；普通修改不新增写前READ_STALLED、repairPlan或写后快照扫描。交验不等于成功，可能提前消耗修复机会；保持60工具/三次修复及原公共协议。

正式已有Vue普通修改还支持首次成功写入前的纠偏与交验，前提是有效repair_count明确仍有正式修复机会。仅在完整成功纯读批次结束、无待写文件且配图满足时，连续四次读取请求前最终模型消息中已完整可见、内容未变的文件给一次固定modifyReadFeedback；纠偏后再连续四次可见重复，或剩余共享工具<=12时交回原构建与审查。投影省略后的补读不计可见重复，但仍计共享预算；新信息、不完整或未知结果打断连续计数。整批工具照常执行，可能跨过阈值，不承诺准确剩余12次。私有警告及计数阶段初始化、checkpoint恢复保留，旧字段缺失从未知起算；反馈仅临时加入模型消息，不写入业务上下文、父图、Reviewer或公共事件，成功写入后不再注入。首次生成、legacy、正式repair、缺轮次/无剩余修复机会、图片或文件未就绪沿原策略；不新增普通修改错误码，不套用repairPlan，不将交验当作成功或源码变化证明。固定MODIFY_PREWRITE_*原因只沿原日志记录安全计数。仍可能消耗修复机会、遇到工作集或上下文超限；保持60工具/3修复及现有质量门禁。

正式 Vue 修复在本阶段首次成功写入前，仅将请求前模型最终消息中已完整可见且内容未变的读取计为无效重复。连续四次后向模型发送一次固定纠偏；纠偏后继续四次可见重复且仍未成功写入，以 `VUE_REPAIR_READ_STALLED` 终止。被投影省略后的补读单独计数，仍执行并计入60次共享额度，不能无限豁免或视为进展。纠偏后仅返回完成文本而未成功写入也会失败。判断在完整纯读工具批次结束后执行；新信息、非读取和未知/截断结果打断连续计数，同批写入立即使旧可见指纹失效。可见路径/内容指纹仅在适配器局部返回及Vue子图私有进度保存，不进模型、普通日志或公共事件；checkpoint恢复保留，旧状态缺字段按未知起算。原有成功写入后的交回验证策略继续生效，不代表修复质量已通过。

正式Vue修复取得严格单/多Reviewer问题与本轮安全快照文件清单后，若模型提供 `repair_patch` 能力，优先使用工作流托管补丁。正式OpenAI兼容适配器已提供该能力。流程固定为：模型仅选择当前问题的1至4个清单内必要文件，工作流逐个通过Spring读取；模型仅返回最多12条path/old/new精确替换，最多修改两个已读文件，工作流整批校验后逐个file_modify；全部显式成功后推进已尝试问题，最终重新构建/Reviewer。模型不返回工具、计划、换集或完成声明。old须非空且在顺序应用时恰好匹配一次，每个目标文件必须实际变化；以读取全文/结果全文调用现有修改网关，不新增工具契约。失败或未知写入停止，可能保留前一文件变更，不保证多文件原子性、并发CAS或Vue回滚。

托管流程的读取与写入均计入原60共享工具/3次修复，选择至少保留一个写工具，写入整批执行前再次检查预算。完整写入批次后仍保留下一修复12次/末轮4次预留交验及图片/待写文件边界，提前交验不等于成功。模型每次最多返回两个文件的补丁，读取由工作流逐个调度；补丁阶段所有本次读取必须同时放入原24KiB两层转义及实际输入预算，否则明确失败，不裁半份源码。每个工具独立检查点，稳定ID/游标恢复不重新发送已提交节点；不承诺任意外部故障exactly-once。私有阶段、问题游标和源码仅留Vue子图，不进父图或公共事件；模型只看当前问题和白名单业务约束，旧工具历史仍持久化。格式/范围/补丁错误每阶段共享两次纠偏，仍错以VUE_REPAIR_PLAN_INVALID停止；未明确成功的写入以VUE_REPAIR_WORKSET_STALLED停止。取消和预算异常沿原路径，推进仅代表已尝试，原确定性构建与审查仍可拒绝。有限依赖、清单、输入预算及补丁语义仍可能不足。

缺少该可选能力的注入模型、缺字段旧checkpoint继续原 `repairWork` 协议；无严格问题/安全清单、首次生成、普通修改和legacy保持原路径，不在执行中故障降级。原协议单审查最多4项、多审查最多12项；模型按首个未完成问题提出 `repairPlan={issueIndex,files}`，每个工作集最多3个清单内文件。计划可同轮请求工具，整批范围校验先于执行；活动计划建立后不能通过Reviewer文字路径、目录扫描、第四文件或跳项扩大操作范围。成功写入后，模型单独返回 `completedIssueIndex` 声明该项待验证；同问题换工作集也需先有显式成功写入。这些声明不代表问题已解决。

新初始化的正式repairWork在每个问题第一次建立计划前，可省略repairPlan，仅用file_read预读安全清单内最多4次必要依赖；重复/失败也占次数，整批校验后才执行并计入60共享工具，每轮仍最多两个。repairWork.phase/preReadRemaining指引预读或编辑，额度为零可直接建计划，不能继续纯读耗尽最后写入工具。建立计划即关闭该问题预读，活动集读写仍最多3文件；不能撤销计划或换集重获预读。非末项合法完成声明为下一问题重置预读，旧checkpoint缺私有计数不自动启用。预读结果沿原24KiB完整历史投影，可能省略旧结果；活动集仍要求最新完整结果同时放入24KiB及实际输入预算，超限明确失败，不裁半份源码。最后一项合法声明直接交回原图片/文件检查及构建/Reviewer，省去额外结束模型轮次；错误/重复声明仍拒绝，合法响应后清除过期repairPlanFeedback。私有预读计数仅子图保存及恢复，不进父图/公共事件/日志；超限沿原停滞错误及固定诊断，不能据旧摘要倒推预读细节。不新增正式修复额度或放宽质量门禁，不保证依赖足够、修改收敛或浏览器交互正确；首次生成、普通修改、legacy及无安全问题清单沿原路径。

可信必填属性构建失败也可启用同一工作集：Spring `project_build` 在 `VUE_COMPONENT_CONTRACT_FAILED` 时可附加最多4个严格 `componentIssues={file,component,prop}`，来自现有可信脚本而非自由报错解析。Python 只在有有效证据时经网关读取当前源码快照；快照完整非空、统计一致、问题调用方属于安全清单时形成私有 `TECHNICAL_ERROR` 问题。同调用文件按首次出现顺序合并属性证据；超过600字符时在完整条目间拆分，不丢弃证据，不合并不同调用文件或Reviewer问题。每项仍需成功写入和显式声明，再交回构建与审查。快照只提供允许路径，不整体加入修复模型。结构化证据不进父图和公共事件；旧网关无字段、其他构建错误及不完整清单沿原路径，快照工具故障或取消仍传播。Java/Python 需同步部署；文件清单不替代 Spring 沙箱权限。此检查仍只覆盖有限静态 props，不证明对象字段或浏览器功能正确。

本地真实验收代理 `scripts/acceptance_model_proxy.py` 默认dry-run；`--execute`默认最多60次发送许可。仅在用户明确授权不限调用次数的新一轮验收使用互斥参数`--unlimited`，以独立账本的`max_calls=null`表示无上限；原有限账本不可切换模式。两种模式均发送前持久化计数，失败/取消不退款、重启保留，账本写失败拒绝新调用；SSE验收运行器支持null上限并记录计数差值。该开关不改变生产60工具及正式修复次数。

工作集内最新、未被修改失效的完整读取一起进入最终模型消息；超过24KiB历史或实际输入预算则以 `VUE_CONTEXT_BUDGET_EXCEEDED` 明确停止，不轮流省略必要文件或裁半份源码。每工作集连续三个完整纯读批次后，下一工具批次须含写操作；当前工作集首次成功写入前，纯读取批次若会耗尽剩余模型工具，整批按原停滞纠偏拒绝，保留额度用于最小有效写入，不制造无效写入。每工作集只容许一次纯规划，计划/完成声明错误与非法JSON共用每阶段两次格式纠偏，持续错误分别返回 `VUE_REPAIR_PLAN_INVALID` / `VUE_REPAIR_WORKSET_STALLED`。失败批次不执行工具。阶段切换重置、checkpoint恢复保留工作进度；旧检查点缺工作集字段、无可用结构化问题或清单时沿用原修复路径，不伪造任务。截断快照的已提供安全路径不代表全工程清单；清单外新文件、未知依赖不在该工作集可写范围。共享60工具、默认三次正式修复、写后取证/预算预留及重建审查仍生效，原交回验证策略可能在逐项声明完成前触发，不能将此视为全部问题通过。修复提示同时核对生产者与消费组件的对象字段，但提示不保证模型收敛；运行时显式配置可调整修复次数，当前源码和本地默认均为3次。

Spring 强制构建在 npm/dist 和必填属性检查后，依次执行可信脚本的事件、锚点检查，成功时组合各项覆盖摘要。事件检查只支持有限静态本地 SFC 与运行时字面 `defineEmits`：显式关闭属性透传且可确定的未知自定义监听返回 `VUE_EVENT_CONTRACT_FAILED`，进入原有限修复；默认透传的疑似错接仅提供 Reviewer 提示，不能单独作为拒绝依据。动态、类型、展开、attrs、词法作用域等不支持情况跳过，不要求所有已声明事件都有监听。事件检查环境/协议异常返回 `VUE_EVENT_CHECK_UNAVAILABLE`，直接失败，不要求模型修复环境。锚点跳过原因明确保留；这些检查不证明完整事件、导航或浏览器功能通过，已有 dist 快路径不重检。

事件协议 v3 保留独立的 `payloadChecked/payloadSkipped/payloadAdvisories`：有限字面对象发出、最多两跳单参数原样转发与接收函数顶层对象解构，可以提供 `MISSING_DESTRUCTURED_KEYS` 线索，最多四条、每条最多四个键；该线索只供 Reviewer 对照源码，不能单独阻断。载荷遍历支持不遮蔽组件/函数/emitter 的单变量 `in/of` 单标识符循环及直接监听器；名称硬门禁仍跳过循环作用域。复杂循环、slot、动态/展开/默认值/类型与不完整信息保守跳过；两类计数覆盖不同，均不代表全工程事件链或浏览器功能通过。协议失败继续按环境错误处理。

v3 的14字段另含 `argumentChecked/argumentSkipped/argumentAdvisories`：仅分析直接父子监听、零形参普通函数及同事件全部来源均为有界字符串的第一个载荷参数（emit 恰好两个参数、每字符串最多80字符、最多32来源）。多个不同字符串交给忽略参数的函数时，至多输出四条 `IGNORED_LITERAL_VARIANTS` 位置线索，不输出字面值。动态求值、循环重绑定、箭头/异步/生成器/嵌套函数、arguments/this、类型或不完整来源等保守跳过；不扩大为通用数据流分析。Java与可信脚本必须同步部署，旧v2按协议错误失败。生成、审查与修复提示核对入口值、父级接收及最终目标/状态；合法忽略参数不应判错，不能仅据线索拒绝，也不凭电商首页需求补做支付订单。原60工具/三次修复及输出额度不变。

验证子图私有 `verification_history` 按轮次记录产物校验、构建和质量审查的固定判定、错误码、问题码及工具/读写/重复读取计数，最多36项。Vue修复的白名单异常出口最佳努力保存repair/ERROR及可见重复、补读计数；没有完成或结果未知的工具不能被计为成功。保存失败不覆盖原错误，取消继续传播。同轮同阶段重放替换旧项；新候选清空当前审查诊断并保留历史。两次严格白名单投影后进入PostgreSQL `ai_workflow_status.status_payload`，后续缺少私有字段的父图节点保留已保存历史，沿用原TTL，不新增表迁移。诊断不进入模型或公共事件，不保存源码、路径、供应商正文或Reviewer理由；数据库故障或非白名单异常仍可能没有现场摘要，不能据摘要还原完整审查意见。

单 Reviewer 输出解析异常额外记录固定 `outputReason`：`INCOMPLETE`、`RESPONSE_TOO_LARGE`、`DUPLICATE_KEY`、`INVALID_JSON`、`INVALID_SCHEMA`、`VERDICT_ISSUES_MISMATCH`、`FEEDBACK_TOO_LARGE` 或 `UNCLASSIFIED`。结束原因优先，其后依次检查响应大小、JSON、schema、判定组合及反馈大小；只看固定验证类型，不保存原始解析错误。正常结果日志为 `NONE`。公共错误仍为 `QUALITY_REVIEW_INVALID_OUTPUT` 或 `QUALITY_REVIEW_INCOMPLETE`，不新增自动重试或修复。

解析异常节点在原样抛出前，最佳努力通过既有双白名单保存 `quality_review/ERROR` 历史，仅此类记录允许 `outputReason`，且问题数为零。普通保存或日志失败不能替换解析错误；取消继续传播。该摘要写入不意味着异常节点完成、图检查点成功或请求可恢复，数据库不可用时仍可能缺失该记录；诊断不进入父图、修复模型或公共事件。历史未知格式不能由本机制追溯还原，多 Reviewer 路径保持原行为。

当前默认三次修复、60次共享工具额度；未新增Vue回滚或自动恢复。实现、验证与下一轮工作见 [质量优化交接](../doc/generation-quality-optimization-20261123-handoff.md)。

## 可选：知识库客服

客服使用独立的 Embedding 和 Milvus 配置，回答模型复用 `AI_SERVICE_MODEL_*`。启用前需准备以下依赖：

| 配置 | 说明 |
| --- | --- |
| `AI_SERVICE_CUSTOMER_SERVICE_RAG_ENABLED=true` | 开启 Python 客服组件；Spring 也需开启 `AI_CUSTOMER_SERVICE_ENABLED` |
| `AI_SERVICE_CLOSEAI_API_KEY`、`AI_SERVICE_CLOSEAI_BASE_URL` | Embedding 服务凭据与地址 |
| `AI_SERVICE_RAG_EMBEDDING_MODEL`、`AI_SERVICE_RAG_EMBEDDING_DIMENSION` | 默认 `openai:text-embedding-3-large`、`3072`，需与向量库一致 |
| `AI_SERVICE_MILVUS_URI`、`AI_SERVICE_MILVUS_TOKEN` | Milvus 连接信息 |
| `AI_SERVICE_MILVUS_COLLECTION_ALIAS` | 知识别名，需与 Spring 配置一致 |
| `AI_SERVICE_RAG_OSS_ALLOWED_HOSTS` | 允许下载知识文档的 OSS HTTPS 主机白名单；Spring 需配置 OSS |
| `AI_SERVICE_RAG_RERANKER_PROVIDER` | 默认 `local_cross_encoder`，需要 CUDA；无 GPU 时可设为 `disabled` |

默认本地重排模型为 `BAAI/bge-reranker-v2-m3`，同一模型与设备只允许一个进程持有。禁用重排时不要设置 `AI_SERVICE_RAG_MIN_RERANK_SCORE`；当前没有可直接通过 `remote_api` 启用的远程重排实现。

知识文档通过 Spring 管理端上传和维护。已有知识库升级应先阅读 [知识库 v2 迁移](../doc/customer-service-knowledge-v2-migration.md) 和 [权威发布迁移](../doc/customer-service-knowledge-publication-migration.md)。权威发布默认关闭；持久启用后不能通过关闭配置退回旧模式。

客服健康接口为 `GET /internal/v1/customer-service/health`，需要内部 Bearer 令牌。健康检查不发送真实聊天或 Embedding 请求，实际问答效果需另行验证。

## Docker 运行

在本目录执行：

```powershell
docker build -t yu-ai-service:local .
docker run --rm --name yu-ai-service -p 8000:8000 --env-file .env yu-ai-service:local
```

容器不会自动创建 Spring、PostgreSQL 或 Milvus。Docker Desktop 下连接宿主机服务使用 `host.docker.internal`；同一 Docker 网络中的服务使用各自服务名。容器中的 `localhost` 指向容器自身。

现有镜像未配置 GPU 运行环境，启用本地重排器时需另行准备。内部令牌和模型密钥通过运行环境注入，不写入镜像。

## 接口与运行边界

业务接口均要求 `Authorization: Bearer <内部令牌>`，由 Spring 调用；健康接口无需鉴权。

| 接口 | 用途 |
| --- | --- |
| `POST /internal/v1/route` | 选择生成类型 |
| `POST /internal/v1/generations:stream` | 执行生成，返回 NDJSON 事件流 |
| `POST /internal/v1/generations/{request_id}:cancel` | 取消指定应用的当前请求 |
| `POST /internal/v1/customer-service/answers` | 知识库问答 |

完整路由与请求字段见 [routes.py](src/ai_service/api/routes.py) 和 [schemas.py](src/ai_service/api/schemas.py)。Python 内部 JSON 接口不使用 Spring 的 `BaseResponse` 包装。

- HTML 和多文件网页通过校验后由 Spring 发布；Vue 直接修改工程文件，取消或失败不保证回滚。
- Vue 首次生成仍默认搜索图片（明确不配图时跳过），但自动返回的 `imageAssets` 仅供参考，`context.imageUsagePolicy=optional`，未采用不会触发 `VUE_IMAGE_USAGE_MISSING`。原始需求经既有有限规则识别为明确新增、替换、搜索或修复图片时，策略为 `required`，有搜索结果却未成功写入 URL 仍在两次提醒后失败；搜索无结果继续沿原降级路径。策略由服务端依据本轮原文生成，不信任 metadata 同名字段。
- 图片策略在生成、单/多 Reviewer 和修复中保留。旧上下文缺策略或值未知时沿原用图检查；可选素材满足的是循环放行条件，不会自动设置 `imageAssetsApplied`。成功写入 URL 也不证明图片可见、网络可达或浏览器交互通过。详见 [配图策略修复交接](../doc/vue-image-usage-policy-handoff.md)。
- checkpoint 用于请求级状态，不是长期记忆；目前没有生产自动续跑、任务重新认领或事件断线重放。
- 默认允许 checkpoint 不可用时降级执行，此时 `ready` 返回 503；需要严格持久化时开启 `AI_SERVICE_CHECKPOINT_REQUIRED`。
- 自动构建与模型审查不代表页面所有交互均已验证。模型工具历史有独立大小限制，扩大上下文窗口不会自动提高该限制。
- `.env`、日志、调试缓存和 checkpoint 可能包含敏感信息，不应提交到仓库。checkpoint 的完整状态可能包含提示词与源码。

## 测试与调试

常规检查在本目录执行：

```powershell
uv run python -m compileall -q src
uv run pytest
uv lock --check
```

常规测试使用 Fake 或注入式 Provider，不调用真实模型。PostgreSQL 等集成测试需显式启用并准备对应资源；离线测试通过不等于真实模型或端到端验收通过。资源测试要求见 [开发协作规范](../AGENTS.md)。

需要可视化调试时使用下文的 Studio；IDE 调试另见 [PyCharm 调试说明](../doc/knowledge-pycharm-debug.md)。

## LangSmith 监控与 Studio 图调试

### 已有接入及配置

业务服务在 `app.py` 组装 [LangSmithTracer](src/ai_service/infrastructure/langsmith_tracing.py)，由生成工作流和节点记录有限元数据。SDK 已在 `pyproject.toml` / `uv.lock` 中，无需重新接入。复用原私有 `.env` 的配置：

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_API_KEY=填写已有的LangSmith密钥
LANGSMITH_PROJECT=Yuki
```

这里的 `Yuki` 对应本次本地配置；可以选择自己的项目名，endpoint 必须匹配账号区域。业务追踪器要求 tracing、endpoint、key 同时有效；仅配置 key 不会启用。`LANGGRAPH_API_KEY` 兼容别名只在 Studio 启动入口中处理，业务监控使用 `LANGSMITH_API_KEY`。

在 `ai-service/` 运行并保持 Spring、前端可用：

```powershell
uv sync --frozen --python 3.12
uv run python -m ai_service.server
```

修改配置后需重启 Python。前端实际生成应用后，到 [LangSmith](https://smith.langchain.com) 的 Tracing 中选择配置项目。通过 `request_id` / `app_id` 元数据关联 `input_guard`、`context_prepare`、生成/审查/修复节点与请求级 `generation` 记录。业务成功/失败以元数据 `status`、`error_code` 判断，不把 LangSmith 行本身没有 SDK 异常等同于业务成功。

当前实现通过官方 `RunTree` API 发送独立摘要，并显式关闭业务图的自动全量追踪。可以查看节点耗时、生成类型、修复/工具次数及白名单诊断；inputs/outputs 有意为空，不上传原始需求、源码或完整模型对话。不是嵌套的完整调用树，不保证每个节点都有记录，也没有模型 token/费用明细。旁路队列饱和或网络超时可能丢记录，不改变业务终态。

若界面没有记录，依次检查项目名、密钥所属区域/权限、进程环境变量覆盖、Python 重启，以及日志中的 `LangSmith tracing failed`。现有发送超时较短（连接/读取各 1 秒），网络慢时可能丢追踪；`/health/ready` 不验证 LangSmith。不要通过关闭脱敏或打印密钥排查网络。

### 启动本地图调试服务

项目已提供 [langgraph.json](langgraph.json)、[studio_server.py](src/ai_service/studio_server.py) 和 [studio_graph.py](src/ai_service/studio_graph.py)。CLI 不在常规业务依赖中；以下命令在临时覆盖环境提供已验证版本，保留现有业务锁：

```powershell
Set-Location D:/VibeForge/yu-ai-code-mother-pythonAIOnly-version/ai-service
uv sync --frozen --python 3.12
uv run --no-sync --with "langgraph-cli[inmem]==0.4.43" --with "langgraph-api==0.5.42" python -m ai_service.studio_server
```

入口读取当前目录 `.env`，配置 Windows 子进程 UTF-8，监听 `127.0.0.1:2024`，关闭自动打开浏览器和热重载。修改图源码后需重启该命令。不要使用 `langgraph up` 的默认 8123 端口，它与本项目 Spring 冲突。

- 健康检查：`Invoke-RestMethod http://127.0.0.1:2024/ok`。
- 本地 API 文档：`http://127.0.0.1:2024/docs`。
- [打开 Studio](https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024)，登录 LangSmith 后选择 `yu_ai_generation`，使用 Graph 模式。
- 本地开发服务只监听回环地址；使用同一台电脑的浏览器连接，浏览器询问本地网络访问时按实际调试需要允许。
- 正常业务仍运行在 8000，Spring 仍指向 8000。Studio 使用自己的线程和本地开发存储 `.langgraph_api/`，不加载业务 PostgreSQL 的历史任务，不会自动捕获前端请求。

该入口和 `langgraph.json` 都将 Studio 进程的 `LANGSMITH_TRACING` 设为 false，用于本地图调试；这不改变业务进程的脱敏监控。关闭自动 trace 不代表 Agent Server 完全无网络通信：CLI 仍可能进行鉴权和产品元数据通信。Studio 可见完整状态，调试目录不得提交。

### 节点断点、状态与继续执行

1. 在前端创建专用测试应用，记下其 appId。不要复用正在生成的应用。
2. Studio 选择 `yu_ai_generation` → 新建 Thread → Input 的 **View Raw**，填入下方状态。字段使用 snake_case，不是 FastAPI 请求的 camelCase，也不是通用聊天模板的 `messages`。
3. 点击 **Interrupt**，设置在 `input_guard` **之前**暂停，再 Submit。此时尚未调用审核模型。
4. 将下一个断点设在 `generation_prepare` **之前**，点击 **Continue**。这一步会调用真实输入审核模型和只读 Spring `artifact_context`，可检查 `input_review`、`context.currentArtifact`。
5. 如只核对接线与上下文，到此停止继续执行。修改状态可用 **Edit node state → Fork**，从检查点重跑可用 **Re-run from here**；重跑可能重复执行模型或工具。

```json
{
  "app_id": "替换为专用测试应用ID",
  "request_id": "studio-替换为本次唯一UUID",
  "thread_id": "替换为Studio当前线程ID",
  "prompt": "检查这个现有 HTML 计数页面。",
  "code_gen_type": "HTML",
  "conversation": [],
  "metadata": {},
  "repair_count": 0,
  "tool_call_count": 0
}
```

`code_gen_type` 可为 `HTML`、`MULTI_FILE`、`VUE_PROJECT`，应与测试应用一致。上例采用 HTML，避免 Vue 初次上下文准备自动搜索图片。`request_id` 每次新执行应唯一，同一断点续跑保留该值；`thread_id` 使用 Studio 当前线程 ID，与适配器的请求上下文一致。

图适配器直接运行父图，未经过 Spring 创建任务、持久化仲裁与租约登记。继续执行生成节点会使用真实模型，Vue 工具会修改项目文件；静态发布仍受 Spring 的任务仲裁限制，手填 requestId 不能获得合法发布资格。不要伪造任务记录或绕过网关来让 Studio 发布成功。完整业务生成/发布验收仍从前端或 Spring 入口发起；Studio 的取消、Fork 和本地 checkpoint 不等同于业务任务恢复。

### 本次验证及官方参考

2026-11-23 已使用现有配置读取 LangSmith 项目及近期节点记录，HTTP 200，记录 inputs/outputs 为空；追踪专项 13 项测试通过。已用上述版本启动 Studio，`/ok`、图结构与 schema 返回 200，并验证 `input_guard` 前暂停、继续到 `generation_prepare` 前暂停；没有执行写文件/发布节点。本次验证的是本地 Agent Server API，未替用户完成 Studio 网页登录。

- [官方：手动 RunTree 追踪](https://docs.langchain.com/langsmith/annotate-code#use-the-runtree-api)
- [官方：本地 Agent Server 开发](https://docs.langchain.com/langsmith/local-server)
- [官方：Studio 输入、断点与线程操作](https://docs.langchain.com/langsmith/use-studio)

## 目录与专题文档

```text
src/ai_service/
  app.py           应用组装与生命周期
  config.py        配置定义与校验
  server.py        服务启动入口
  api/             HTTP 路由与请求响应模型
  orchestration/   工作流、子图、节点与评估工具
  models/          模型、Embedding 与重排适配器
  prompts/         生成、审查及客服提示词
  infrastructure/  checkpoint、Spring 网关与向量存储
  contracts/       Spring/Python 工具契约
tests/             单元、契约与集成测试
evaluation/        固定评估样本
```

- [平台介绍与完整启动](../README.md)
- [生成任务、数据库迁移与发布](../doc/generation-task-ledger.md)
- [产品知识库与评估](../doc/knowledge/product/README.md)
- [客服 RAG 逐轮实验与验收记录](../doc/customer-service-rag-rounds-handoff.md)
- [开发协作规范](../AGENTS.md)

历史实验的调用额度、结果和未测项以对应交接记录为准，不代表当前部署状态，也不作为再次执行真实实验的授权。
