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
| `AI_SERVICE_VUE_REVIEW_MAX_TOKENS` | 未设置 | 正式 Vue 单审查及同候选格式纠偏专用。缺省继承普通额度，显式值须为正整数 |
| `AI_SERVICE_VUE_REVIEW_THINKING` | default | 默认不传推理参数。disabled 仅对正式 Vue 单审查及同候选格式纠偏发送 `thinking.type=disabled`。要求供应商支持，不静默回退，不改变输出额度、截断失败或其他模型调用。关闭推理可能影响判定质量 |
| `AI_SERVICE_GENERATION_MAX_TOKENS` | `40960` | HTML/MULTI_FILE/VUE_PROJECT 生成与修复输出额度，含静态文本流 |
| `AI_SERVICE_MODEL_CONTEXT_WINDOW_TOKENS` | `65536` | 上下文窗口，需匹配供应商能力 |
| `AI_SERVICE_INPUT_REVIEW_ENABLED` | `true` | 输入语义审核 |
| `AI_SERVICE_INPUT_REVIEW_TIMEOUT_SECONDS` | `15` | 每次语义审核的本地等待上限（秒） |
| `AI_SERVICE_INPUT_REVIEW_MAX_RETRIES` | `1` | 语义审核不可用时的额外尝试次数，拒绝和澄清不重试 |
| `AI_SERVICE_PROMPT_REWRITE_ENABLED` | `true` | 辅助整理需求，保留原始输入 |
| `AI_SERVICE_PROMPT_REWRITE_MAX_TOKENS` | `1500` | 三类需求整理共用，范围 128–4096。部分模型推理与正文共享额度 |
| `AI_SERVICE_VUE_INITIAL_REWRITE_THINKING` | `default` | 默认不发扩展。仅确认供应商兼容后可选 `disabled`，只对 Vue create 需求整理发送 `thinking.type=disabled`。供应商可能忽略或拒绝，调用失败沿原降级且不重发。保留原文引用校验、15 秒默认超时和硬预算，不影响输入审核、生成、修复、审查及其他类型 |
| `AI_SERVICE_FRONTEND_SKILLS_ENABLED` | `true` | 内置前端生成规则 |
| `AI_SERVICE_MAX_REPAIR_ATTEMPTS` | `3` | 最大自动修复次数 |
| `AI_SERVICE_VUE_MAX_TOOL_CALLS` | `80` | Vue 生成与修复共用，范围 1–120，已有环境显式配置优先 |
| `AI_SERVICE_VUE_EXPLICIT_EDIT_ENABLED` | `true` | 已有 Vue 严格中文逐文件替换，在审查通过后独立核验 |
| `AI_SERVICE_VUE_MODIFY_RESPONSE_FORMAT` | `text` | 供应商支持时可选 `json_object`，限正式已有 Vue 普通修改生成 |
| `AI_SERVICE_VUE_INITIAL_RESPONSE_FORMAT` | `text` | 供应商支持时可选 `json_object`，限正式 Vue 首建的规划及写文件阶段 |
| `AI_SERVICE_VUE_INITIAL_HISTORY_GUARD` | `false` | 仅正式 Vue 首建。在本阶段计划已确认写齐、配图就绪且还有修复机会时，连续 12 次同路径同全文历史重读可在完整纯读批次末交回原构建和审查。含省略补读，可能提前结束必要核对。新信息、写入和不完整读取打断计数，工具照常扣减，原可见重读和额度预留优先。关闭可恢复原策略 |
| `AI_SERVICE_MULTI_AGENT_REVIEW_ENABLED` | `false` | Vue 多角色审查 |
| `AI_SERVICE_CHECKPOINT_ENABLED` | `true` | 工作流状态持久化 |
| `AI_SERVICE_CHECKPOINT_REQUIRED` | `false` | checkpoint 不可用时是否阻止执行 |
| `AI_SERVICE_CHECKPOINT_AUTO_SETUP` | `true` | 启动时初始化 checkpoint 表 |
| `AI_SERVICE_CUSTOMER_SERVICE_RAG_ENABLED` | `false` | 知识库客服 |
| `LANGSMITH_TRACING` | `false` | 可选的脱敏旁路追踪 |

## Vue 修复与验证诊断

隔离实验模块 `vue_target_evaluation` 可通过 `batch` 回调使用 Spring 内部工具 `vue_target_digests`。请求仅传 `codeGenType=VUE_PROJECT` 和 1–48 条明确的 `paths`，只允许 src 下受限的 js、ts、vue、css 文件。Spring 按顺序返回每个文件的路径及 UTF-8 全文 SHA-256，不返回源码，不复用幂等缓存。缺失、非法、超过单文件快照上限或无法完整读取时整批失败。模型不能调用此工具。

实验在起始时核对基线，每轮只为当前审查快照中没有完整证据的目标发起一次批量请求。普通生成与修复没有自动启用。批量请求减少服务间往返，仍需逐文件读取，无法证明整批内容来自同一原子版本。

除可信夹具直接指定预期内容外，隔离实验 `vue_explicit_edit` 还支持有限的中文指令，例如“请把 src/store/b01.js 到 b36.js 中的「原价」全部替换为「售价」，其他内容保持不变。”也可用顿号列出完整路径。仅在原文整体匹配、已有 Vue 清单未截断、每个路径唯一存在时解析。可选的只读参考文件排除在目标之外。否定、例外、未指定文件的业务需求及混合任务均不从中提取局部目标。

基线请求可带 `replacement`，含 `before` 和 `after` 两段非空、互不包含且各至多 128 个 UTF-16 单元的文本。Spring 在同一次读取上计算原文 `sha256` 和全量字面替换后的 `expectedSha256`，不写文件。新旧值均不存在或结果超限时整批拒绝。复核时只比较原始预期与当前摘要。字面匹配包含注释和字符串，不能验证业务含义、非目标文件未变化或浏览器交互。

正式逐项修复的计划拒绝保持原公开错误码及每阶段两次共享格式纠偏。内部新增16种固定计划拒绝原因，并为连续纯读后须写入单列 `WRITE_REQUIRED_AFTER_READS`；每次拒绝只记录原因、布尔状态和有界计数，不保存路径、工具参数、源码或Reviewer正文。终止时可在既有repair/ERROR历史中保存严格白名单的 `planRejection`，沿原双重投影、36项及TTL，不增加数据库schema。最后拒绝现场保留在Vue子图私有进度，接受响应即清除、新阶段重置、恢复保留，不传模型或公共事件；最终失败现场直接随受控异常保存，避免失败节点未返回时丢失。观察/保存故障不替换原业务错误，取消传播；旧记录不补造原因，因此不能据新分类还原历史两次PLAN_INVALID的具体分支。

“未成功写入就切换活动工作集”使用定向固定反馈：下一轮省略repairPlan和completedIssueIndex，在repairWork.activePlan.files内继续必要读取及最小有效写入。活动计划持续生效，普通后续轮次无需重报；不得用无效写入换取换集资格。TOOL_OUTSIDE_WORKSET也使用定向固定反馈：仅按已接受活动工作集的成功写入状态选择文本，明确allowedFiles是建计划候选清单、工具只能操作activePlan.files。写前沿用原计划完成必要读写；写后可按原协议单独声明当前项待验证，或显式为同一问题换集且同批工具须匹配新计划。被拒响应中的新计划不能重置判断依据，反馈不回显路径、参数或源码。其他拒绝沿原通用反馈，计划比较和全部门禁不变，仍只共享两次格式纠偏；提示不保证真实模型收敛。

输入语义审核日志按本地尝试记录 `attempt` 和 `elapsed_ms`。失败时 `DEADLINE` 表示本层计时器到期，`UPSTREAM_TIMEOUT` 表示本层到期前捕获 TimeoutError，`INVALID_RESULT` 表示 Pydantic 校验失败，其他异常（含 SDK 包装错误）归入 `CALL_ERROR`。日志不包含审核原文或异常正文。耗时覆盖整个调用及结果校验，无法单独推算模型执行时间。一次尝试可能包含 SDK 内部重试。

正式 Vue 单审查可独立设置 `AI_SERVICE_VUE_REVIEW_MAX_TOKENS`，与同候选格式纠偏共用。默认窗口下预留 8192 或 16384 时，扣除协议后可供输入预算检查的空间分别为 53248、45056。推理也可能耗尽输出额度。截断仍报错，输入超限在发送前拒绝。删除该覆盖并重启服务可恢复继承普通额度。首建的 `AI_SERVICE_VUE_INITIAL_RESPONSE_FORMAT` 与审查格式分别生效，供应商须支持对应模式，回退首建可显式设为 `text` 后重启。

生成/修复通过请求级参数覆盖输出额度，不改变共享模型客户端的普通额度；输入审核固定 1024，辅助重写沿用独立配置。配置与每次完整消息预算检查均预留对应输出额度。默认上下文仍为 65536、协议预留 4096，因此生成消息的保守输入空间为 20480；本地扩容值不是默认。供应商必须支持 40960，不自动降额或切模型，工具历史基础上限为 24 KiB，已有 Vue 修改中关联读取的例外见下文。

正式修复在阶段已成功写入、无待写文件且配图满足的完整批次末判断预算：若仍有后续修复机会，剩余共享工具不多于 12 时以 `NEXT_REPAIR_RESERVE` 交回验证；末轮沿用不多于 4 的 `LOW_TOOL_BUDGET`。不截断同批工具，跨过阈值时可能少于 12；旧状态缺少轮次按末轮处理。总额度为80、默认修复三次，不保证下一轮额度足够，也可能提前消耗一次验证机会。

首建格式开关独立于已有工程和审查开关。仅在原始产物明确不存在、携带正式依赖投影且阶段为 `plan_files` 或 `write_files` 时请求指定格式。收尾空工具数组仍需合法 JSON。供应商拒绝不自动降级，空正文、前置说明和错误结构仍走严格校验。修复、兼容入口、静态生成和工具额度不变。更改后重启服务。

正式已有Vue应用的普通修改（vue_agent且原始currentArtifact.exists显式为true）也复用成功写入后的预算交验：连续三个完整成功纯读批次，或剩余共享工具达到原12次下一修复预留阈值时，在同批工具全部执行、无待写文件且配图满足后交回构建与审查；无后续修复机会或旧状态缺轮次用4次。原始基线不会因本次写入改变，首次生成及legacy入口不启用。复用阶段私有成功写入标记和批次计数，恢复保留、旧字段保守；普通修改不新增写前READ_STALLED、repairPlan或写后快照扫描。交验不等于成功，可能提前消耗修复机会；保持80工具/三次修复及原公共协议。

已有项目长链路修改默认共享 80 次工具，下一修复预留仍为 12 次。按完整批次交验，实际位置可跨过第 68 次。可用 `AI_SERVICE_VUE_MAX_TOOL_CALLS=100` 或 `120` 给长任务留出更多工具额度，可能增加调用成本、耗时和上下文压力。普通修改的 JSON 模式仍使用本地严格解析、批次限制与格式纠偏，不影响首次生成、修复或审查。供应商不支持时不会自动降级。更改配置需重启 Python 服务。

明确替换要求 Spring 同步支持 `vue_target_digests`。以下请求会对编号 01 至 48 的文件执行字面替换核验。

```text
把 src/branches/b01.js 到 b48.js 中的「旧」全部替换为「新」。
```

仅完整匹配的原文、未截断且无歧义的已有清单生效，支持 src 下最多 48 个明确文件（顿号分隔）或同目录连续编号，扩展名为 vue、js、ts、css。结构化编辑、附加条件及其他自由文本沿用原路径。字面替换包括注释和字符串。修改前取同一份文件的原始与期望全文摘要，单审查或多审查通过后复用当前完整单文件快照，剩余目标经 Spring 批量补核。摘要不进入模型与公开事件，核验不占模型工具额度。

只有仍为原值的目标会进入普通修复，每轮最多列出六项。末轮完整批次后若仍有本轮未写目标且至少余两次，可继续使用原 4 次预留，重复读取、快照循环、文件和配图约束仍有效。写后按本轮剩余路径更新提示，最终仍需构建、审查和核验。修复用尽仍遗漏返回 `VUE_TARGET_INCOMPLETE`，非预期变化返回 `VUE_TARGET_DIVERGED`，无法取证返回 `VUE_TARGET_UNVERIFIED`。旧检查点缺基线时不逆推。核验不覆盖非目标文件、跨文件原子性或交互效果，失败不回滚 Vue 源码。

正式已有 Vue 普通修改未进入文件规划时，收到无效工具响应（非法 JSON 或无效结构），会丢弃整轮并将本阶段后续批次降为每轮最多一个工具。格式重试仍最多两次，批次超限或截断仍走独立的原重试计数。修改纠偏只在生成模型投影中说明实际批次上限，按工具数组元素计数，不要求重新规划。单处优先精确替换，小文件多处联动仅在当前完整源码可见且能保留其余内容时建议整份写回。该提示不能证明无意外改动，仍须验证。首次、兼容入口和修复的格式策略不变。

正式已有 Vue 应用的普通修改在模型投影中移除已被替代的读取摘要，优先保留最近整批的完整读取。摘要和最新单条结果仍须先满足 24 KiB。最近批次大小为 1 或 2 且最新结果为完整读取时，向前试放未失效的完整读取可用 32 KiB 总历史上限（两层 JSON 转义后），每次仍检查实际模型输入。默认窗口下保守输入只有 20480 字节，无法保证同时容纳两份源码。首次生成、修复与持久化审计不变。放不下时整份省略并在预算允许时提示缩小工作集；最新结果超限仍失败。首次成功写入前且具备后续修复机会时，连续两个完整纯读批次若每项都是因省略重读最近同路径、未变化的完整源码，给一次定向提示；提醒后再连续两个这样的批次即交回原构建和审查。模型未提供可见性、失败、截断、读取新信息或混合工具批次不累计。保留已可见重读守卫与 12 次预留阈值，交验不等于修改完成，也不承诺模型一定收敛。

正式已有Vue普通修改还支持首次成功写入前的纠偏与交验，前提是有效repair_count明确仍有正式修复机会。仅在完整成功纯读批次结束、无待写文件且配图满足时，连续四次读取请求前最终模型消息中已完整可见、内容未变的文件给一次固定modifyReadFeedback；纠偏后再连续四次可见重复，或剩余共享工具<=12时交回原构建与审查。投影省略后的补读不计可见重复，但仍计共享预算；新信息、不完整或未知结果打断连续计数。整批工具照常执行，可能跨过阈值，不承诺准确剩余12次。私有警告及计数阶段初始化、checkpoint恢复保留，旧字段缺失从未知起算；反馈仅临时加入模型消息，不写入业务上下文、父图、Reviewer或公共事件，成功写入后不再注入。首次生成、legacy、正式repair、缺轮次/无剩余修复机会、图片或文件未就绪沿原策略；不新增普通修改错误码，不套用repairPlan，不将交验当作成功或源码变化证明。固定MODIFY_PREWRITE_*原因只沿原日志记录安全计数。仍可能消耗修复机会、遇到工作集或上下文超限；保持80工具/3修复及现有质量门禁。

普通 Vue 修复（走工具循环且未启用 `repairWork`）使用已有工程专用系统提示，不再附加首次规划、脚手架和静态产物输出说明。仍复用原工具契约和已准备的前端辅助规则，要求按报告最小读写，不把省略的源码当作缺失。仅当本轮 `build.built` 明确为 `false` 时，用简短的保留现状约束替代详细渲染案例，为构建报错和完整源码留空间；当 `build.built` 明确为 `true` 且存在 `qualityReview.repairFeedback` 时，先使用完整 Vue 渲染证据指导；仅在本地消息投影返回 `VUE_CONTEXT_BUDGET_EXCEEDED` 时，改用保留作用域、状态归属、布局及同口径数量约束的精简指导，按原预算重新投影一次。不截断源码、不删除原审查反馈，也不增加供应商调用；仍放不下则继续拒绝。工具历史 24 KiB、实际消息输入预算、共享 80 工具和正式修复次数不变；最新完整结果放不下仍拒绝。首次生成、已有项目普通修改、托管补丁、静态修复与 Reviewer 不使用该回退。减少固定提示占用不保证任何项目都能容纳或模型一定收敛。

带 `repairWork` 的 Vue 工具循环修复默认仍使用完整提示。仅当带工具历史的本地投影单独因模型输入超限（`MODEL_INPUT`）而失败时，用已有工程说明替换含首次规划的生成提示，保留完整渲染证据、修复规则、前端辅助规则和工作集工具契约，对原载荷重投影一次。历史字节超限、两种限制同时超限、无工具历史的直接输入检查均沿原路径；不追加供应商调用，不放宽工具额度或裁切必需源码。仍超限则拒绝。此调整不改变 `repair_patch` 或提前交验条件。

`orchestration.vue_edit_evaluation.unconfirmed_targets` 仅供离线核对显式给定的目标全文、可信工具记录及有界快照。成功写入只能证明发生过操作，后续完整读取或快照可推翻该证据。它不解析自然语言，不接入线上审查，不能替代最终逐文件和浏览器核验。

Vue 模型请求最终因预算被本地拒绝时，编排记录一条 `Vue context budget rejected`，按 `request_id` 关联阶段、判定点及已用工具次数。`MODEL_INPUT`、`HISTORY_BYTES`、`HISTORY_AND_MODEL_INPUT` 分别表示整条消息、工具历史（首次生成含依赖投影）或两者超限；日志包含可用的字节估算及上限，未测量的值为 `None`。判定点区分历史摘要、最新结果、活动修复工作集、首次依赖和托管读取。托管读取不完整记录固定原因，不宣称已测得超限。正常省略可选历史、或详细提示超限后精简版成功，均不算最终拒绝。不记录路径、源码、请求正文，不写模型上下文、checkpoint 或公共事件；错误码及预算不变。

正式 Vue 修复在本阶段首次成功写入前，仅将请求前模型最终消息中已完整可见且内容未变的读取计为无效重复。连续四次后向模型发送一次固定纠偏；纠偏后继续四次可见重复且仍未成功写入，以 `VUE_REPAIR_READ_STALLED` 终止。被投影省略后的补读单独计数，仍执行并计入80次共享额度，不能无限豁免或视为进展。纠偏后仅返回完成文本而未成功写入也会失败。判断在完整纯读工具批次结束后执行；新信息、非读取和未知/截断结果打断连续计数，同批写入立即使旧可见指纹失效。可见路径/内容指纹仅在适配器局部返回及Vue子图私有进度保存，不进模型、普通日志或公共事件；checkpoint恢复保留，旧状态缺字段按未知起算。原有成功写入后的交回验证策略继续生效，不代表修复质量已通过。

正式Vue修复取得严格单/多Reviewer问题与本轮安全快照文件清单后，若模型提供 `repair_patch` 能力，优先使用工作流托管补丁。正式OpenAI兼容适配器已提供该能力。流程固定为：模型选择当前问题的 1–4 个清单内必要读取文件（`readFiles`），并声明其中 1–2 个必须修改的文件（`writeFiles`）。读前预留全部写目标的工具额度，Spring 逐个读取。模型随后返回 1–12 条 `path/old/new` 精确替换，必须恰好覆盖全部已声明目标，其余读取文件仅作依赖。整批通过范围、精确匹配和写前语法校验后，才逐个 `file_modify`；全部显式成功后推进已尝试问题，最终重新构建/Reviewer。模型不返回工具、计划、换集或完成声明。old须非空且在顺序应用时恰好匹配一次，每个目标文件必须实际变化；以读取全文/结果全文调用现有修改网关，不新增工具契约。失败或未知写入停止，可能保留前一文件变更，不保证多文件原子性、并发CAS或Vue回滚。

托管流程的读取与写入均计入默认80共享工具/3次修复，选择至少保留一个写工具，写入整批执行前再次检查预算。完整写入批次后仍保留下一修复12次/末轮4次预留交验及图片/待写文件边界，提前交验不等于成功。模型每次最多返回两个文件的补丁，读取由工作流逐个调度；选择阶段复用验证快照中最多24个完整文件的两层JSON源码大小估值，成功读取和写入后刷新。估值只供模型选文件，字段、路径和业务上下文另占空间。补丁请求只投影本问题最新的一批完整读取，去除旧工具摘要，发送前同时检查24 KiB两层转义上限和实际请求的模型输入预算。读取不完整或预算超限仍以 `VUE_CONTEXT_BUDGET_EXCEEDED` 停止。日志只记固定原因和文件数、字节数等数值。每个工具独立检查点，稳定ID/游标恢复不重新发送已提交节点；不承诺任意外部故障exactly-once。私有阶段、问题游标和源码仅留Vue子图，不进父图或公共事件；模型只看当前问题和白名单业务约束，旧工具历史仍持久化。格式/范围/补丁错误每阶段共享两次纠偏，仍错以VUE_REPAIR_PLAN_INVALID停止；未明确成功的写入以VUE_REPAIR_WORKSET_STALLED停止。取消和预算异常沿原路径，推进仅代表已尝试，原确定性构建与审查仍可拒绝。有限依赖、清单、输入预算及补丁语义仍可能不足。

缺少该可选能力的注入模型、缺字段旧checkpoint继续原 `repairWork` 协议；无严格问题/安全清单、首次生成、普通修改和legacy保持原路径，不在执行中故障降级。原协议单审查最多4项、多审查最多12项；模型按首个未完成问题提出 `repairPlan={issueIndex,files}`，每个工作集最多3个清单内文件。计划可同轮请求工具，整批范围校验先于执行；活动计划建立后不能通过Reviewer文字路径、目录扫描、第四文件或跳项扩大操作范围。成功写入后，模型单独返回 `completedIssueIndex` 声明该项待验证；同问题换工作集也需先有显式成功写入。这些声明不代表问题已解决。

新初始化的正式repairWork在每个问题第一次建立计划前，可省略repairPlan，仅用file_read预读安全清单内最多4次必要依赖；重复/失败也占次数，整批校验后才执行并计入80共享工具，每轮仍最多两个。repairWork.phase/preReadRemaining指引预读或编辑，额度为零可直接建计划，不能继续纯读耗尽最后写入工具。建立计划即关闭该问题预读，活动集读写仍最多3文件；不能撤销计划或换集重获预读。非末项合法完成声明为下一问题重置预读，旧checkpoint缺私有计数不自动启用。预读结果沿原24KiB完整历史投影，可能省略旧结果；活动集仍要求最新完整结果同时放入24KiB及实际输入预算，超限明确失败，不裁半份源码。最后一项合法声明直接交回原图片/文件检查及构建/Reviewer，省去额外结束模型轮次；错误/重复声明仍拒绝，合法响应后清除过期repairPlanFeedback。私有预读计数仅子图保存及恢复，不进父图/公共事件/日志；超限沿原停滞错误及固定诊断，不能据旧摘要倒推预读细节。不新增正式修复额度或放宽质量门禁，不保证依赖足够、修改收敛或浏览器交互正确；首次生成、普通修改、legacy及无安全问题清单沿原路径。

托管补丁选择读取文件时，按快照或最近成功读写得到的源码大小估值，加上两层 JSON 转义后的最小工具封装做预检。估算超过 24 KiB 时，在发起读取前以 `READ_SET_TOO_LARGE` 退回当前问题重选并消耗一次原有纠偏。缺少估值的文件只计封装，读取后按真实载荷检查历史字节和模型总输入。托管补丁拒绝时，用固定类别区分 JSON、载荷字段与条目、目标未读、旧片段未命中或多处命中。数组类型错误、空数组、条数超限及已声明目标不匹配分别记录固定原因。读前和写前拒绝仍共享原两次纠偏；旧检查点缺少写目标字段时沿原协议，不猜测目标。不自动将确需超过两个文件的问题拆成部分补丁；可在需求或审查层拆成可独立验证的问题。

当 `patch` 响应涉及三个或更多不同写目标（`PATCH_FILES`），整批拒绝，不预检、不写入。下一次模型调用保留同一问题和完整读取，明确区分只读依赖与一到两个必要写目标，并要求重做完整 `patches`；不会自动裁掉多余目标或重读文件。仍共享每阶段两次格式纠偏，持续违规返回 `VUE_REPAIR_PLAN_INVALID`；不增加模型工具、上下文或正式修复额度。固定反馈和分类日志不包含违规响应内容。

可信必填属性构建失败也可启用同一工作集：Spring `project_build` 在 `VUE_COMPONENT_CONTRACT_FAILED` 时可附加最多4个严格 `componentIssues={file,component,prop}`，来自现有可信脚本而非自由报错解析。Python 只在有有效证据时经网关读取当前源码快照；快照完整非空、统计一致、问题调用方属于安全清单时形成私有 `TECHNICAL_ERROR` 问题。同调用文件按首次出现顺序合并属性证据；超过600字符时在完整条目间拆分，不丢弃证据，不合并不同调用文件或Reviewer问题。每项仍需成功写入和显式声明，再交回构建与审查。快照只提供允许路径，不整体加入修复模型。结构化证据不进父图和公共事件；旧网关无字段、其他构建错误及不完整清单沿原路径，快照工具故障或取消仍传播。Java/Python 需同步部署；文件清单不替代 Spring 沙箱权限。此检查仍只覆盖有限静态 props，不证明对象字段或浏览器功能正确。

本地真实验收代理 `scripts/acceptance_model_proxy.py` 默认dry-run；`--execute`默认最多60次发送许可。仅在用户明确授权不限调用次数的新一轮验收使用互斥参数`--unlimited`，以独立账本的`max_calls=null`表示无上限；原有限账本不可切换模式。两种模式均发送前持久化计数，失败/取消不退款、重启保留，账本写失败拒绝新调用；SSE验收运行器支持null上限并记录计数差值。该开关不改变生产80工具及正式修复次数。

工作集内最新、未被修改失效的完整读取一起进入最终模型消息；超过24KiB历史或实际输入预算则以 `VUE_CONTEXT_BUDGET_EXCEEDED` 明确停止，不轮流省略必要文件或裁半份源码。每工作集连续三个完整纯读批次后，下一工具批次须含写操作；当前工作集首次成功写入前，纯读取批次若会耗尽剩余模型工具，整批按原停滞纠偏拒绝，保留额度用于最小有效写入，不制造无效写入。每工作集只容许一次纯规划，计划/完成声明错误与非法JSON共用每阶段两次格式纠偏，持续错误分别返回 `VUE_REPAIR_PLAN_INVALID` / `VUE_REPAIR_WORKSET_STALLED`。失败批次不执行工具。阶段切换重置、checkpoint恢复保留工作进度；旧检查点缺工作集字段、无可用结构化问题或清单时沿用原修复路径，不伪造任务。截断快照的已提供安全路径不代表全工程清单；清单外新文件、未知依赖不在该工作集可写范围。共享80工具、默认三次正式修复、写后取证/预算预留及重建审查仍生效，原交回验证策略可能在逐项声明完成前触发，不能将此视为全部问题通过。修复提示同时核对生产者与消费组件的对象字段，但提示不保证模型收敛；运行时显式配置可调整修复次数，当前源码和本地默认均为3次。

Spring 强制构建在 npm/dist 和必填属性检查后，依次执行可信脚本的事件、锚点检查，成功时组合各项覆盖摘要。事件检查只支持有限静态本地 SFC 与运行时字面 `defineEmits`：显式关闭属性透传且可确定的未知自定义监听返回 `VUE_EVENT_CONTRACT_FAILED`，进入原有限修复；默认透传的疑似错接仅提供 Reviewer 提示，不能单独作为拒绝依据。动态、类型、展开、attrs、词法作用域等不支持情况跳过，不要求所有已声明事件都有监听。事件检查环境/协议异常返回 `VUE_EVENT_CHECK_UNAVAILABLE`，直接失败，不要求模型修复环境。锚点之后运行 `--ids`，仅对有限静态入口和可确定同屏的字面 ID 报 `VUE_DUPLICATE_ID`。该检查不可用时返回 `VUE_SOURCE_CHECK_UNAVAILABLE` 并直接失败。npm 报确切缺失导出时，`--exports` 与 Rollup 诊断交叉确认后可附加证据，取证不可用则沿原 npm 失败处理。两类 `sourceIssues` 最多四条，每条含 `file`、`relatedFile`、`symbol`，仅在完整有界快照包含两处安全路径时开启原私有托管修复工作集。锚点跳过原因明确保留；这些检查不证明完整事件、导航或浏览器功能通过，已有 dist 快路径不重检。

事件协议 v3 保留独立的 `payloadChecked/payloadSkipped/payloadAdvisories`：有限字面对象发出、最多两跳单参数原样转发与接收函数顶层对象解构，可以提供 `MISSING_DESTRUCTURED_KEYS` 线索，最多四条、每条最多四个键；该线索只供 Reviewer 对照源码，不能单独阻断。载荷遍历支持不遮蔽组件/函数/emitter 的单变量 `in/of` 单标识符循环及直接监听器；名称硬门禁仍跳过循环作用域。复杂循环、slot、动态/展开/默认值/类型与不完整信息保守跳过；两类计数覆盖不同，均不代表全工程事件链或浏览器功能通过。协议失败继续按环境错误处理。

v3 的14字段另含 `argumentChecked/argumentSkipped/argumentAdvisories`：仅分析直接父子监听、零形参普通函数及同事件全部来源均为有界字符串的第一个载荷参数（emit 恰好两个参数、每字符串最多80字符、最多32来源）。多个不同字符串交给忽略参数的函数时，至多输出四条 `IGNORED_LITERAL_VARIANTS` 位置线索，不输出字面值。动态求值、循环重绑定、箭头/异步/生成器/嵌套函数、arguments/this、类型或不完整来源等保守跳过；不扩大为通用数据流分析。Java与可信脚本必须同步部署，旧v2按协议错误失败。生成、审查与修复提示核对入口值、父级接收及最终目标/状态；合法忽略参数不应判错，不能仅据线索拒绝，也不凭电商首页需求补做支付订单。默认80工具/三次修复及输出额度不变。

验证子图私有 `verification_history` 按轮次记录产物校验、构建和质量审查的固定判定、错误码、问题码及工具/读写/重复读取计数，最多36项。Vue修复的白名单异常出口最佳努力保存repair/ERROR及可见重复、补读计数；没有完成或结果未知的工具不能被计为成功。保存失败不覆盖原错误，取消继续传播。同轮同阶段重放替换旧项；新候选清空当前审查诊断并保留历史。两次严格白名单投影后进入PostgreSQL `ai_workflow_status.status_payload`，后续缺少私有字段的父图节点保留已保存历史，沿用原TTL，不新增表迁移。诊断不进入模型或公共事件，不保存源码、路径、供应商正文或Reviewer理由；数据库故障或非白名单异常仍可能没有现场摘要，不能据摘要还原完整审查意见。

单 Reviewer 输出解析异常额外记录固定 `outputReason`：`INCOMPLETE`、`RESPONSE_TOO_LARGE`、`DUPLICATE_KEY`、`INVALID_JSON`、`INVALID_SCHEMA`、`VERDICT_ISSUES_MISMATCH`、`FEEDBACK_TOO_LARGE` 或 `UNCLASSIFIED`。结束原因优先，其后依次检查响应大小、JSON、schema、判定组合及反馈大小；只看固定验证类型，不保存原始解析错误。正常结果日志为 `NONE`。公共错误仍为 `QUALITY_REVIEW_INVALID_OUTPUT` 或 `QUALITY_REVIEW_INCOMPLETE`，正式 Vue 单 Reviewer 默认只对同一候选进行一次格式纠偏，覆盖非法 JSON、重复键、schema 或判定组合错误及反馈过长。纠偏不附带原响应，结束不完整、传输错误和取消直接传播。`AI_SERVICE_VUE_REVIEW_FORMAT_RETRY=false` 可关闭。`AI_SERVICE_VUE_REVIEW_RESPONSE_FORMAT` 默认 `text`，确认供应商支持后可设为 `json_object`，本地严格校验始终有效。日志追加尝试序号和固定 schema 违规类别。字段过长、空文本及问题数量超限分别记录固定字段类别，正式 Vue 重试按类别追加对应长度或非空要求。纠偏使用额外模型调用，沿用现有源码修复和工具计数。

解析异常节点在原样抛出前，最佳努力通过既有双白名单保存 `quality_review/ERROR` 历史，仅此类记录允许 `outputReason`，且问题数为零。普通保存或日志失败不能替换解析错误；取消继续传播。该摘要写入不意味着异常节点完成、图检查点成功或请求可恢复，数据库不可用时仍可能缺失该记录；诊断不进入父图、修复模型或公共事件。历史未知格式不能由本机制追溯还原，多 Reviewer 路径保持原行为。

当前默认三次修复、80次共享工具额度；未新增Vue回滚或自动恢复。实现、验证与下一轮工作见 [质量优化交接](../doc/generation-quality-optimization-20261123-handoff.md)。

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

首次生成含共享数据的 Vue 应用时，提示模型先写数据模块，再写消费组件。若后续轮次没有见到完整模块，提示模型读取当前源码核对实际导出、字段与类型。该提示沿原工具网关执行并计入共享工具额度。

Vue 生成与两种修复提示要求核对页面 ID、父子标题和 ARIA 引用，以及图表日期范围与实际数据。单 Reviewer 和多 Reviewer 以可见源码验证相应证据。详见 [电商后台生成修复交接](../docs/vue-commerce-dashboard-repair-handoff-20261126.md)。

## 测试与调试

### Vue 工作流质量检查

仓库根目录执行 `python scripts/quality/check.py` 复现 PR 的三组检查。可追加 `python` 只跑锁文件、静态检查、历史回归及工具协议，或追加 `contracts` 只跑 Java 和 Node。后者使用 JDK 21、Maven、Node 22 及 npm，在 `scripts/quality` 安装锁定的测试依赖，需支持目录联接。初次安装需要网络，无需启动业务服务、数据库或配置模型密钥。

首次运行完整检查前，在仓库根目录执行 `npm ci --prefix scripts/quality --ignore-scripts` 和 `node scripts/quality/node_modules/playwright/cli.js install chromium --only-shell`。安装后可用 `python scripts/quality/check.py browser` 单独离线执行固定页面正反例。缺少浏览器会报错。PR 不运行历史产物、真实模型、全量测试、真实 PostgreSQL 或独立前端。详见[阶段 C](../docs/vue-functional-regression-20261229.md)。

Vue 单审查和多角色审查提示要求沿可见源码推演筛选前后与重置后的列表，区分用户明确要求的源数据修改与展示变化。若用户要求按源记录展示或筛选，审查提示要求检查消费端常量覆盖并给出可见错项，保留明确统一展示的例外。源值正确时托管提示优先修复错误覆盖。声明 writeFiles 的托管修复在对应问题中优先考虑允许范围内的源文件。选择提示明确写目标也计入一至四个读取路径，按需补充直接依赖。超过两个互相独立、可单独生效的源记录文件时，提示要求本次只选一至两个写目标，不强拆耦合修改。仍严格校验原始响应，不自动裁剪或拆批，不保证其余目标会被处理。提示不会扩大读取范围、增加工具预算或自动核验源记录。生产请求不启动 Playwright。

在本目录使用 Python 3.12、uv 和本机 Node.js。首次执行 `uv sync --frozen` 安装锁定的开发工具。
Pyright basic 和 Ruff 默认只检查 `pyproject.toml` 列出的五个模块（Vue 工具循环、可见读取、上下文、子图及其状态定义）。
基础进度字段由初始化函数一次提供，依赖、可见性和托管补丁字段按阶段补充。修改字段时同步检查入口及后续读取。

```powershell
uv lock --check
uv run --frozen pyright
uv run --frozen ruff check
uv run --frozen ruff format --check --output-format concise
uv run --frozen pytest tests/test_vue_progress_contract.py
uv run --frozen pytest --cov=src/ai_service --cov-report=term
```

覆盖率按源目录采集，避免测试收集前预先导入业务模块。在仓库根目录可用
`uv run --project ai-service --frozen pre-commit run --all-files` 验证只读 Ruff 钩子。
需要本地提交时自动运行，可在根目录执行 `uv run --project ai-service --frozen pre-commit install`。

#### Vue 阶段状态和交验边界

子图入口把历史迁到私有通道，沿用请求累计工具数。每个新阶段重新建立基础进度，写入标记默认关闭，读批次计数为零。以下标记由入口设置，工具节点记录真实结果，批次结束后才判断交验。交验仍需原构建及审查。

| 路径 | 入口与阶段字段 | 退出边界 |
|---|---|---|
| 首次生成 | 基线明确不存在时启用 dependency_context_enabled 和 initial_handoff_enabled | 已确认规划文件与配图就绪后，使用首次生成的重复读和预留判断 |
| 已有应用修改 | 基线明确存在时启用 modify_batch_context_enabled | 写前区分可见重复和省略补读，写后符合条件才按额度或只读批次交验 |
| 普通修复 | 清除上阶段反馈，repair_count 加一，按证据决定 repair_work | 写前有单独的停滞规则，写后检查写入循环、重复读取及额度 |
| 托管修复 | 具备工作集和补丁能力时初始化 managed_patch，清空 repair_work | select、读取、patch、预检、写入依次执行，托管分支独立决定下一步 |

普通修改和普通修复写后仍有后续机会时预留 12 次，末轮或缺轮次时用 4 次。与连续三个完整纯读批次同时触发时，额度诊断优先。该判断不覆盖首次生成或托管分支。

### 常规回归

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

### 托管补丁写前语法预检（2026-11-26）

正式 Vue 托管补丁精确替换成功后，先经非模型工具 `vue_patch_validate` 检查整批最多两个候选，再排入写工具。候选每文件最多12000字符；Spring 在系统临时目录调用可信解析器，覆盖普通 Vue SFC、JS/MJS、TS 及 CSS 的有限脚本、模板与样式语法，不读取原文件作为候选，不执行组件、不加载用户构建配置。外部块、未知语言/文件等不可覆盖范围显式不可用。样式效果、宏语义、模块接口与浏览器行为不在此预检保证内。

固定语法诊断只进入当前补丁纠偏，使用原有每阶段两次格式重试；拒绝时整批零写入，不额外消耗正式修复轮次。环境或协议失败为 `VUE_PATCH_CHECK_UNAVAILABLE`，不让模型修复环境。自动检查不计模型工具次数，不改变80工具/三次正式修复。候选与位置不进入公共事件/工具历史，Spring 不缓存候选；临时文件尽力清理。取消照常传播。检查通过不是构建或功能成功，多文件后续写入仍非事务，也没有并发原子快照或 Vue 回滚保证。

### 首次 Vue 生成的依赖源码上下文（2026-11-26）

正式 `vue_agent` 且原始 `currentArtifact.exists` 显式为 false 时，生成子图私有工作集保留本阶段 Spring 明确成功 `file_write` 的完整源码及完整 `file_read`。只接受 src/ 下有限安全相对路径的 Vue/JS/MJS/TS 文本，含安全 Unicode 文件名；空文本可作为完整空模块，不表示接口存在。每文件最多12000字符/48000字节、最多24文件/60000字符，超限按完整文件淘汰最旧记录。任何修改/删除及未知或失败的同路径写/读先失效旧记录，不从片段或成功声明猜当前全文。

适配器将这些全文作为 `vueDependencyContext.files` 的不可信源码证据发送，帮助后续消费者核对实际导出、字段/类型、props及事件名/载荷，而不是生成新的摘要契约或执行用户模块。最新工具结果优先，完整共享模块及近期组件次之，旧工具历史最后；依赖证据与工具历史合计遵守原24KiB两层JSON转义上限，并受实际输入预算约束。`omittedFiles` 只列本阶段有记录、在最终消息两处均未提供同身份同全文的依赖；从最新批次、较早工具历史恢复的完整读取也会移除对应省略标记。试放时以同一份省略清单计入24KiB和实际输入预算；截断、失效或内容不同的读取不取消标记。确有必要才走原file_read补读，不自动遍历或增加工具额度。只在私有子图checkpoint恢复工作集，阶段出口清空，不回传父图/Reviewer/公共事件，持久审计工具参数仍不复制写入全文。普通日志仅保留投影文件数、省略数及合计字节数。

首次生成还会在同一预算内，先尝试保留最近完整工具批次中较早的完整未失效读取，再选择其他依赖，避免双读取批次的首项长期被角色排序挤掉。私有`latest_batch_size`仅在完整批次后更新、阶段初始化归零、checkpoint恢复保留；旧字段缺失或非法大小沿原最新单结果策略。适配器消费`latestBatchSize`后不将其发送给模型；同身份且全文一致的读取与依赖不重复发送。放不下的较早结果仍整份省略，最新结果放不下仍按原错误拒绝，不能保证整个批次总可见或模型收敛。不改变普通修改、正式修复、legacy或四次可见重读交验规则，仍80工具/三次修复。

首次生成的非空文件计划无待写项，且最近批次大小有效时，在保护最新结果及最近完整批次后，于最近六条工具结果中，额外尝试保留最近批次之前最多两条完整且未失效的读取，再按角色选择依赖。超限仍整份省略，旧状态尚无有效批次时沿原排序。这个优先级可能挤出其他可选依赖，不保证更少模型调用或读取次数；不改 24 KiB、实际输入上限、审计、修复预留或普通修改/修复。

失效比较保守识别点段、反斜杠、大小写及Windows路径段尾点/空格别名，不因此放宽收录路径。模型消息中的旧读取也在后续同身份操作后标记失效，避免从旧历史恢复过期源码；只改变临时投影，不删除原工具审计，不保证外部并发修改可见。

### 首次 Vue 生成写后交验（2026-11-27）

正式首次生成的新阶段启用私有交验保护。只有非空filePlan的全部路径均有本阶段明确成功写入、后续同身份失败写/修改/删除已失效相应确认、图片就绪、至少一次明确成功写入且repair_count明确仍有正式修复机会时，连续四次请求前最终模型消息中完整可见且结果未变的file_read才允许在完整纯读批次结束后交回原构建与Reviewer。可见性包括预算投影实际保留的依赖全文，不包括omittedFiles或未发送的历史。新内容、非读取、失败/截断/未知结果重置计数，写操作使同批旧可见指纹失效；不跳过同批后续工具。

同一写完资格下，首次生成在任一完整工具批次结束后若还剩1–12次共享工具，直接交回同一构建与Reviewer，为可能的正式修复预留额度，不要求四次可见重读或纯读批次。已接受的整批读写执行完才判断；按默认每批最多两工具，在已具备资格后跨过阈值通常保留11或12次，晚满足资格可能更少，余额为0不走预留。当前计划尚未写完、图片未就绪或无明确修复机会沿原流程；提前交验后不再继续该次生成自检写入，必要改动由正式修复处理。

交验不是成功或全工程无变化证明，可能提前消耗修复机会。不新增自动读取、模型调用、快照或预算；省略补读及无可见性仍照常执行计费，不把必要补读归为已可见重复。启用/计划确认/计数只在子图checkpoint恢复，旧checkpoint缺证据保守关闭，不进模型/父图/Reviewer/公共事件。日志用固定原因 `INITIAL_VISIBLE_READ_LIMIT` 或 `INITIAL_NEXT_REPAIR_RESERVE` 及已有安全计数；普通修改、正式repair及legacy保持原阈值。

本地规则选择器版本4新增responsive-containment@1，来源 `docs/vue-dependency-context-handoff-20261126.md`，指导授权范围内Grid/Flex子项收缩与表格/图表局部滚动，要求真实测量根宽再宣称窄屏通过。原文和结构化单属性范围优先，旧准备结果不追补；规则不是视觉门禁，不自动验证浏览器，也不扩大修改范围。

首次规划的 pendingFiles/nextWriteFiles按配置样式、共享源码、组件、视图、App、main提供有限写入顺序建议，角色排序不是导入拓扑或新硬门禁。普通修改、正式修复、legacy及旧checkpoint缺启用字段均沿原协议；不跨请求保留记忆。不新增工具、依赖或供应商调用，仍80工具/三次正式修复。源码可见不证明模型遵循、接口兼容、完整工程状态、构建或浏览器功能正确；并发外部写入与旧调用恢复不由此保证。

### Vue控件所有权与重复ID覆盖

Vue生成、单/多Reviewer及原修复消息共用有界源码所有权指导：同一列表的搜索、过滤和计数由一处持有或显式受控同步；独立列表可各自持有状态，不凭同名标题或多入口直接判错。沿当前可见调用及初始化值核对，不假设未要求的子组件独立挂载来拒绝已受控实现；原文和单属性范围仍优先。这是提示而非确定性语义门禁，不能保证模型遵循或消除误报。

Spring可信重复ID脚本在原静态入口和有界扫描内，允许静态事件监听及原生input/select/textarea的无参数v-model节点提供同屏字面ID证据。条件/循环、动态或展开监听、组件模型、动态ID/内容覆盖、插槽、未知及歧义组件仍保守跳过；覆盖属性按连字符归一化，内建组件不按同名导入解析。缺证据不代表没有重复。

Node内部 `--ids` 返回v2覆盖计数、跳过原因及截断标志，Java严格校验并把有限摘要组合进原构建message，保留旧v1证据协议兼容；Spring/Python网关版本和sourceIssues结构不变。VUE_DUPLICATE_ID仍沿原正式有限修复，环境/协议错误仍VUE_SOURCE_CHECK_UNAVAILABLE直接失败。没有新增模型调用、生产浏览器门禁、工具或修复预算。真实验收与未通过项见 `docs/vue-duplicate-controls-handoff-20261127.md`（仓库根目录）。

### Vue有限布局证据指导（2026-11-27）

生成、普通/托管修复及单/多审查消息共用`VUE_LAYOUT_CONTAINMENT`。提示沿可见模板、实际CSS加载和定位祖先核对滚动容器中的绝对定位或屏幕阅读器标签，允许局部relative及其他合法包含块，不一律要求特定定位，也不通过根hidden裁掉内容。共享类需核对实际生效选择器；panel等可仅作语义钩子，等效元素/属性选择器合法，纯卡片外观或偏好不得单独阻断，原文和单属性范围优先。

不改变HTML/MULTI_FILE消息、现有responsive-containment@1及准备结果复用，不新增模型调用阶段、错误码、工具或生产视觉门禁，仍80工具/三次正式修复。提示不保证Reviewer遵循，不能将源码推测或PASS当像素验证。本轮实际仍观察到Reviewer对缺卡片外观的过度拒绝，以及新样本的件数/明细不一致；不称全部应用质量通过。

仓库根目录的`scripts/lib/vue-layout-probe.mjs`提供独立本地浏览器几何观测，记录根scrollWidth/clientWidth、LTR/RTL局部滚动及有限绝对定位/裁切线索，观测后恢复滚动。只证明被测视口与状态；局部水平相交不证明无遮挡可点击，AX测试不代表完整辅助技术验收。显式运行真实Edge夹具：

```powershell
$env:VUE_LAYOUT_BROWSER='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
node --test scripts/tests/vue-layout-probe.test.mjs
```

不设置浏览器路径时集成项跳过，不能把跳过当实测通过。浏览器进程和临时配置独占，导航按主框架loader等待，允许重定向；这些脚本不连接个人浏览器、不修补生成源码。逐轮证据、提示版本与未测项见根目录`docs/vue-scroll-containment-handoff-20261127.md`。

### Vue数量与明细口径指导（2026-11-27）

`VUE_QUANTITY_CONSISTENCY`供生成、普通/托管修复及单/多审查复用：仅沿可见的同一订单、完整且同过滤/分页/时间口径明细核对件数，优先由业务数量派生；种类按页面明确的商品或规格口径，不机械等于明细行数或固定SKU去重，`items`也可能是数组。运费、优惠和退款可解释金额差异，正确静态汇总或上游值不因消费模板没有重复计算被要求重构；分页总数不直接与当前页比较。原始需求和结构化单属性范围优先，缺失/截断不臆断，不为凑数更改明细、金额或文案。

多Reviewer验证节点现在也复用`vue_review_context`字段白名单，保留修改前`currentArtifact`、顶层`editIntent`、图片策略/素材、准备结果、最近六条有界用户历史及初始需求；旧工具源码和规划反馈不进入审查。历史沿原UTF-16上限裁剪，但基线/素材字段不是新做逐字段大小裁剪，实际模型输入仍沿原预算检查、过大失败，不保证任意基线可装入。生成/修复的持久化工具历史不删。

本轮未新增通用数据门禁、模型阶段、公共事件、工具或预算，HTML/MULTI_FILE提示不变。真实Reviewer最终对已知数量错误仍两次漏检，并对分页对照一次误报，不能把提示和Fake通过当成语义保证。正常业务修复及新生成的浏览器结果、耗费与剩余风险见根目录`docs/vue-quantity-consistency-handoff-20261127.md`。

### Vue 模拟趋势时间口径（2026-11-30）

Vue 生成、详细质量修复、工作集/托管补丁及单/多审查使用共享指导：仅在首次生成或获授权调整的本地模拟趋势中，沿实际渲染路径核对样本日期、统计窗口和标签。如果固定样本与运行日窗口完全错开，在未指定口径时可明确标注演示基准日，或在新建演示中使用同一运行窗口的模拟数据；汇总仍由实际样本派生。明确要求真实当前日、指定时区/窗口或保留历史数据时保留合法零值，已有应用未授权修改的数据及趋势保持原状，未使用的辅助函数不能替代渲染证据。

普通质量修复的预算回退保留精简时间口径提示；普通构建失败的精简提示与静态生成/审查/修复不变。此改动是提示约束，不是非零门禁或自动改写，不增加模型调用、工具、历史窗口或修复额度。真实对照结果及限制见 `docs/vue-generation-failure-diagnosis-20261130.md`。

### 已有 Vue 修改中的静态标题线索

普通修改的原文含“标题”且最新工具为完整读取时，若最近被省略的有效读取与最新读取两条合计已超过 24 KiB，模型投影可在省略摘要中附加一条 `staticHeadingHint`。仅识别简单 Vue 模板中单个不带属性的 h1–h6 字面标题，最多 64 字符。属性、插值、多标题等情况保守跳过。线索是不可信的已读文本，不能代替目标文件全文，也不能证明页面实际显示。先保留原有完整结果，再试放线索和对应说明，历史或实际输入超限就撤回。可见性指纹、审计记录、工具和修复额度不变。首次生成、普通修复和托管补丁不启用。写前重复读取纠偏已触发且线索保留时，额外提示区分文字来源和待写文件。纯引用可沿用字面标题，修改仍需目标全文。额外提示放不下则仅撤回提示。见[依赖对照](../docs/vue-dependency-replay-20261228.md)。实验范围见[专项交接](../docs/vue-heading-localization-20261228.md)。

### Vue 重复读取判定的计算成本

模型消息中已有可见指纹时，只计算本次完整读取的指纹。查找历史补读时，从最近一条开始直接比较同路径完整文本，不再对每个旧版本重复计算指纹。曾读到同一版本仍可计入补读总量，普通修改的连续省略判定还要求可见性已知且最近一次同路径操作就是该完整读取。历史中的写入、未知或截断结果仍打断连续性。新旧判定对照见[写后补读交接](../docs/vue-postwrite-evidence-20261228.md)。这项优化不缓存文件、不省略实际工具，也不改变模型消息、工具额度或交验条件。
