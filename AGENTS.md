# AGENTS.md

本文件供后续 AI Agent 和开发协作者使用。修改代码前先阅读本文件，再结合任务查看相关源码、模块 README 和设计文档。不要把规划中的能力当成已经实现的能力。

Python AI 专用版本迁移：2026-11-23。根 README 面向使用者，本文件面向开发协作，`ai-service/README.md` 描述 Python 运行细节；修改相关行为时同步对应文档，不将历史验收结果写成本轮已验证。

## AI 质量治理交接

执行本轮路线中的质量治理或 AI 生成效果优化时，先读 [进度与交接](docs/ai-quality-handoff.md)，从首个未完成项继续。每轮结束前主动更新同一文档的进度、验证证据、未完成项和下一步，部分完成、失败或受阻也要记录，无需用户再提醒。四阶段验收完成后才进入效果优化，遵守文档中的排除范围。仅咨询或用户明确要求只读时不改文件。

## 项目概览

`yu-ai-code-mother` 当前由两个服务组成，并配套一个独立前端仓库：

- Spring Boot 业务后端：负责用户与应用权限、聊天记录、文件安全、代码保存与构建、部署、下载、社区和管理后台，并维持面向前端的 SSE 协议。
- Python AI 服务：位于 `ai-service/`，使用 FastAPI、LangChain 和 LangGraph，负责模型调用、生成类型路由、工作流编排、质量检查、有限修复和工具调用决策。
- Vue 前端：默认位于同级目录 `D:/VibeForge/yu-ai-code-mother-frontend`，负责应用生成对话、SSE 消费、预览、部署、下载和社区界面。它是独立 Git 仓库，不要在后端仓库中假定其工作树状态。

Spring 是业务数据和项目文件的唯一所有者。Python 不访问 MySQL，也不直接操作生成项目目录；需要文件或构建操作时必须调用 Spring 内部工具网关。

主要技术栈：

- Java 21、Spring Boot 3.5.4、MyBatis-Flex、MySQL
- Redis、Spring Session、Redisson、Caffeine
- Python 3.12、FastAPI、LangChain、LangGraph、uv
- DeepSeek/OpenAI 兼容聊天模型
- Selenium、WebDriverManager、Knife4j、springdoc-openapi、Lombok

本版本所有 AI 执行均由 Python 服务负责。Java AI 框架、旧图实验、模型配置和回退链路已移除；图片搜索迁为普通业务工具继续供内部网关调用。不得重新引入 Java 模型执行或灰度回退。早于迁移的设计与验收文档仅作历史档案。

默认本地服务：

- Spring Boot：`http://localhost:8123/api`
- Python AI 服务：`http://localhost:8000`
- MySQL：`jdbc:mysql://localhost:3306/yu_ai_code_mother`
- Spring Redis：`localhost:6379/1`
- Python checkpoint PostgreSQL：默认数据库 `yu_ai_checkpoint`，本地 Docker 通常映射到 `localhost:5432`
- Vue 前端：`http://localhost:5173`

## 常用命令

在仓库根目录执行 Spring 命令：

```powershell
mvn clean -DskipTests compile
.\mvnw.cmd compile
.\mvnw.cmd test
.\mvnw.cmd package -DskipTests
.\mvnw.cmd spring-boot:run
```

在 `ai-service` 目录执行 Python 命令：

```powershell
cd ai-service
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
uv sync --frozen --python 3.12
uv run python -m ai_service.server

uv run python -m compileall -q src
uv run pytest
uv lock --check
```

Windows 优先使用 `ai_service.server`，它为 psycopg 异步 checkpoint 配置 SelectorEventLoop。只在 `.env` 不存在时复制样例，避免覆盖已有配置；样例默认使用宿主机 `localhost` 地址，Docker 内连接宿主机时需改为 `host.docker.internal`，并统一双向令牌。从原项目迁移时优先复用有效私有配置，不用样例覆盖真实配置。

健康检查：

```powershell
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
```

在同级前端仓库执行：

```powershell
Set-Location D:/VibeForge/yu-ai-code-mother-frontend
node --test --experimental-strip-types tests/optimizePrompt.test.ts tests/generationStreamProgress.test.ts tests/previewRefreshCoordinator.test.ts
npm run type-check
npm run build-only
```

接口回归脚本位于 `scripts/`。运行前确认 Spring、MySQL、Redis 和任务需要的 Python AI 服务均已启动。

## 目录结构

Spring 业务后端：

- `src/main/java/com/yupi/yuaicodemother/controller`：HTTP 控制器；普通 JSON 接口返回 `BaseResponse<T>`，SSE、下载和静态资源按各自协议返回。
- `src/main/java/com/yupi/yuaicodemother/service`：业务接口与实现。
- `src/main/java/com/yupi/yuaicodemother/mapper`：MyBatis-Flex Mapper；XML 位于 `src/main/resources/mapper`。
- `src/main/java/com/yupi/yuaicodemother/model`：entity、DTO 和 VO。
- `src/main/java/com/yupi/yuaicodemother/common`、`exception`：通用响应和异常处理。
- `src/main/java/com/yupi/yuaicodemother/ratelimit`：限流注解、切面和 Redisson 配置。
- `src/main/java/com/yupi/yuaicodemother/ai`：Python AI 服务客户端、协议 DTO 和内部工具边界。
- `src/main/java/com/yupi/yuaicodemother/ai/gateway`：`AiGenerationGateway` 及唯一 Python HTTP 实现 `LangGraphAiGenerationGateway`。
- `src/main/java/com/yupi/yuaicodemother/image`：内部网关使用的普通图片搜索工具与资源 DTO，无模型框架依赖。
- `src/main/java/com/yupi/yuaicodemother/controller/InternalAiToolsController.java`：Python 调用的内部文件与构建工具边界。
- `src/main/java/com/yupi/yuaicodemother/core`：代码解析、保存、构建和流处理。
- `src/main/java/com/yupi/yuaicodemother/core/artifact`：不可变产物、校验、源码快照、MySQL 代际与活动指针。
- `src/main/java/com/yupi/yuaicodemother/service/impl/GenerationTaskServiceImpl.java`：任务台账、执行所有者登记与心跳续写。
- `src/main/java/com/yupi/yuaicodemother/config/GenerationTaskHeartbeatConfiguration.java`：默认任务和生成心跳的独立调度器。

Python AI 服务：

- `ai-service/src/ai_service/app.py`：FastAPI 应用工厂和依赖组装入口。
- `ai-service/src/ai_service/config.py`：`AI_SERVICE_*` 配置。
- `ai-service/src/ai_service/api`：鉴权依赖、内部路由和请求响应模型。
- `ai-service/src/ai_service/orchestration`：LangGraph 工作流、事件和协作式取消。
- `ai-service/src/ai_service/orchestration/subgraphs`：静态生成、Vue 工具循环和验证修复子图，以及独立状态 schema。
- `ai-service/src/ai_service/orchestration/nodes`：输入、生成、验证和发布的节点实现。
- `ai-service/src/ai_service/models`：模型协议与 OpenAI 兼容适配器。
- `ai-service/src/ai_service/models/vue_context.py`：仅面向模型消息的 Vue 工具历史投影，不裁剪持久化记录。
- `ai-service/src/ai_service/contracts/internal-ai-tools-v1.json`：Spring/Python 共用工具契约；变动时检查 Java 枚举、schema 与两侧测试。
- `ai-service/src/ai_service/infrastructure`：PostgreSQL checkpoint、初始化命令和 Spring 工具网关客户端。
- `ai-service/tests`：Fake Model 驱动的单元与契约测试，不访问真实模型。

其他目录：

- `sql`：初始化和增量 SQL。
- `doc`：面向项目的设计、启动、接口和交接文档。
- `docs/superpowers`：实施过程中的设计与执行计划。
- `scripts`：本地接口测试和数据脚本。
- `projects`：用户或工具生成的本地产物，默认不要修改或提交。

独立 Vue 前端仓库的相关文件：

- `src/pages/AppChatView.vue`：生成对话、停止操作、预览状态和最终刷新。
- `src/api/app.ts`：SSE 连接与 `business-error` 事件适配。
- `src/utils/generationStreamProgress.ts`：在 Vue 响应式状态之外维护流式进度和有限文本窗口。
- `src/utils/previewRefreshCoordinator.ts`：确保仅在当前生成成功后刷新一次预览。
- `src/utils/optimizePrompt.ts`：按生成类型提供简短、普通用户可理解的优化提示。
- `tests`：前端纯函数和流式状态测试。

## 核心业务模块

- 用户模块：`SysUserController`、`SysUserService`、`SysUserServiceImpl`。
- 应用模块：`AppController`、`AppService`、`AppServiceImpl`。
- 聊天历史：`ChatHistoryController`、`ChatHistoryService`、`ChatHistoryOriginalService`、`ChatHistoryExportService`。
- 社区模块：`CommunityPostController`、`CommunityCommentController`、`CommunityTagController` 及对应 Service。
- 管理概览：`AdminDashboardController`。
- 生成任务：`GenerationTaskService`、`GenerationTaskMapper`、`GenerationTaskVO`；通过 AppController 查询。
- 客服与知识管理：`CustomerServiceController`、`CustomerServiceKnowledgeAdminController`、`CustomerServiceKnowledgeEtlWorker`；Python 负责 ETL、Milvus 检索、重排和引用校验。
- 客服权威发布：`KnowledgePublicationService`、`KnowledgePublicationBootstrapService`、`KnowledgePublicationAliasWorker`；Python 使用 `KnowledgePublicationPreparer` / `PublicationStore` 构建私有候选，`AuthoritativeKnowledgeStore` 维护请求级读快照。
- 部署静态资源：`StaticResourceController`。

应用与代码生成链路：

- 对外入口：`AppController` 的 `/apps/chat/gen/code`，实际路径为 `/api/apps/chat/gen/code`。
- 统一 AI 边界：`AiGenerationGateway`。
- 唯一链路：`LangGraphAiGenerationGateway -> Python /internal/v1/generations:stream`。
- 工具边界：Python 通过 `/api/internal/ai-tools/invoke` 调用 Spring 文件和构建能力。
- 保存、解析、构建：`core/saver`、`core/paser`、`VueProjectBuilder`。

## AI 请求链路

```text
前端 EventSource
  -> AppController
  -> AppServiceImpl
  -> AiGenerationGateway
     -> LangGraphAiGenerationGateway
        -> Python FastAPI NDJSON
        -> LangGraph StateGraph
        -> 模型 / SpringToolGateway
  -> StreamHandlerExecutor
  -> 前端 SSE
```

Python 主图负责输入审核、上下文准备、三个生成子图调度、验证修复子图、静态发布与唯一成功终态。节点实现放在 `nodes/`，阶段输入/内部/输出状态放在 `subgraphs/schemas.py`，不得重新把完整父状态传入子图。子图继承父 checkpointer 与 `{appId}:{requestId}`，不启用跨请求 Agent 记忆。默认最多修复三次（配置可调），Vue 默认总模型工具预算为 60 次，生成和修复共用。

2026-11-10 增加 `context_prepare -> generation_prepare`：后台需求整理和前端辅助规则默认独立开启。规则由 `prompts/frontend_skills.py` 本地白名单提供，非第三方 Skill 脚本运行时；原始需求保持不变，结构化摘要和规则版本经 `context.generationPreparation` 进入生成、审查及修复。重写至多一次供应商调用，故障可降级，取消和硬预算错误不降级。第一期不含浏览器视觉审查，详情见 `doc/generation-preparation-phase-one-handoff.md`。

LangGraph 链路的 HTML/MULTI_FILE 生成与修复支持供应商模型文本流；`content_delta.data.contentMode` 区分 `display_delta` 与 `candidate`，展示分片不得拼成待发布候选或写入最终历史。只有供应商正常结束后才传递完整 candidate；Vue 工具 JSON、路由和质量审查继续使用完整模型响应。

内部事件为 `content_delta`、`tool_started`、`tool_finished`、`node_status`、`completed`、`failed`。Java 网关将 NDJSON 转换为现有流处理器可消费的格式，对外 SSE 协议保持不变。

Python 流边界暂存 `completed` / `failed`，等待后台图执行及 checkpoint 收尾结束后再投递，避免下游收到终态立即断开时取消尚未结束的数据库操作。普通分片仍实时发送；这不代表任意重复取消或数据库故障已得到恢复保证。

流式执行的终态入队前同步进入收尾状态，首次取消仍中断执行，重复取消不再打断异步退出。消费者通过 asyncio/AnyIO 屏蔽等待排空后传播外层取消，HTTP 迭代器必须显式关闭；迟到所有者不得取消或清除替代任务。此保护不新增收尾时限、强制中止、业务恢复或 Vue 回滚，也不适用于任意直接 `run()` 调试取消。

HTML 和 MULTI_FILE 只有通过 Spring 的严格解析、确定性校验和不可变版本发布后才能完成。HTML 默认还会执行 Selenium 浏览器烟测；发布失败、模型长度截断或页面运行检查失败时保留上一活动版本。`GenerationLeaseService` 保留 Redis 入口串行化与实时状态，取消和静态提交资格以 MySQL `generation_arbitration` 为权威；静态发布最终按当前 fence token 更新数据库活动指针。Vue 仍直接修改工程目录，没有同等版本回滚保证。

前端仍实时展示流式输出，但只在非响应式累加器中保留最近 2000 个字符，每 80ms 最多提交一次 Vue 快照，同时显示累计字符数。完成后重新读取服务端聊天历史，不能把这 2000 个字符的临时窗口当成最终完整消息。预览在生成期间保留旧版本，只在当前请求成功后刷新一次；失败、停止和迟到回调不得刷新预览。

## 配置与令牌

Spring 配置：

```yaml
ai:
  service-url: ${AI_SERVICE_URL:http://localhost:8000}
  token: ${AI_SERVICE_INTERNAL_BEARER_TOKEN:}
```

以上为公共 `application.yml` 默认值，默认 profile 为 `local`。本版本无引擎选择配置，Python 是唯一 AI 执行服务。Spring 不自动读取 Python `.env`，也不创建供应商模型 Bean。

Python 配置从 `ai-service/.env` 加载，示例见 `.env.example`。当前两个调用方向共用 Spring 的 `ai.token`，本地联调时以下三处必须一致：

```text
Python AI_SERVICE_INTERNAL_BEARER_TOKEN
= Python AI_SERVICE_SPRING_GATEWAY_BEARER_TOKEN
= Spring AI_SERVICE_INTERNAL_BEARER_TOKEN
```

这些值是自行生成的高强度静态共享密钥，没有自动过期能力。不要提交真实令牌、DeepSeek API Key、OSS 密钥、邮件授权码或 `.env`。生产环境使用密钥管理服务或运行时环境变量，并定期轮换。

## 编码约定

- 新增业务接口遵循 Controller -> Service -> Mapper 分层。
- Controller 返回 `ResultUtils.success(data)` 或抛出 `BusinessException`。
- 参数校验使用 `ThrowUtils.throwIf(...)` 或 `BusinessException(ErrorCode.PARAMS_ERROR, ...)`。
- 权限控制使用 `@AuthCheck`；管理员接口使用 `UserConstant.ADMIN_ROLE`。
- 需要限流的接口使用 `@RateLimit`。
- 数据访问优先使用 MyBatis-Flex；复杂 SQL 放入 mapper XML。
- 新增数据库字段时同步更新 entity、DTO/VO、mapper XML、迁移 SQL 和测试。
- Java AI 改动通过 `AiGenerationGateway` 边界，不在 Controller 中直接调用模型。
- Python API、编排、模型和基础设施分别放入现有四类包，不重新堆回顶层目录。
- AI 服务（`ai-service/`）的 API、配置、编排、模型、基础设施、启动方式或运行行为发生变动时，按影响范围同步更新 `ai-service/README.md`；文档只描述当前已实现并可由代码或测试验证的能力，不把设计规划写成现状。
- 生成或新增的代码必须包含与复杂度相匹配的必要注释；注释统一使用中文，说明设计意图、边界条件、并发/安全约束或非显然的业务规则，禁止用注释重复直白代码。修改现有代码时，将涉及范围内的英文注释改为中文。
- Python 不直接访问 MySQL 或项目目录；文件操作必须经过 Spring 工具网关。
- Vue 强制构建在 npm/dist 检查后运行可信 AST 必填属性检查；资源为 `vue/component-contract-check.cjs`，解析器来自项目 Node 依赖。只对支持的静态本地调用判缺失，动态/类型/展开/默认值/事件属性声明等范围跳过，不执行组件、不改源码。`VUE_COMPONENT_CONTRACT_FAILED` 进入原有限修复，`VUE_COMPONENT_CHECK_UNAVAILABLE` 直接失败，不能让模型修复运行环境。取消沿原进程清理；已有 dist 快路径不重检，失败不回滚源码/dist，不能宣称全工程、全部事件或浏览器功能通过。
- 必填属性通过后同一可信脚本以 `--anchors` 检查有限静态页面闭包的字面同页链接；`VUE_ANCHOR_TARGET_MISSING` 进入原有限修复，`VUE_ANCHOR_CHECK_UNAVAILABLE` 直接失败。路由/插件入口、动态 ID/组件、未知调用、插槽/v-html/自定义指令及不完整扫描跳过；仅支持有限 ASCII 标识，top/空片段/动态或点击接管链接跳过。数据模块内部副作用不在范围；不能据检查通过声称目标唯一、可见或浏览器交互通过，不手工修补失败产物冒充平台修复。
- Markdown 源码附录遍历时剪枝排除 `node_modules/dist/build/target/.git/.mvn/.idea/.vscode`，默认不跟随符号链接，保留项目文本和锁文件；不要恢复为全目录扫描后仅按扩展名过滤。
- 首次 Vue 不配图识别支持有限并列否定及外部/网络图片修饰，保护旧图不等于禁止配图，后句明确新增仍优先。规则不是通用语义理解；生成构建和 Reviewer PASS 不能证明筛选等交互功能通过。
- 修改代码生成类型时检查 `CodeGenTypeEnum`、Python `CodeGenType`、Parser、Saver、Builder、Gateway 和 Workflow。
- 保持公共 SSE 协议兼容；内部 Spring/Python 使用 NDJSON。
- 静态流改动同时检查 `StaticGenerationStreamFrame`、网关、SimpleTextStreamHandler 的展示/候选分离，禁止把修复草稿覆盖最终候选。
- Vue 每轮默认最多两个工具，非法 JSON 每阶段最多额外重试两次，不执行失败轮工具；生成和修复共用总工具预算，不因子图切换重置。
- 正式已有 Vue 普通修改无 filePlan 时，非法工具响应整轮丢弃后本阶段 batch_limit 降为 1，格式与超批计数独立，均不扩额。适配器只对正式 modify_files 的本阶段格式或批次反馈投影定向提示，禁止把反馈原文提升为系统指令。整文件写入提示不保证内容保真，不能绕过构建或审查。

- Vue 修复无本阶段 filePlan 时使用 modify_files，不因初始 currentArtifact.exists=false 重新进入首次规划。新修复入口清除上一阶段 planningFeedback、batchRetryFeedback、vueFormatFeedback，保留本阶段新反馈、完整工具历史和累计预算；不改写原始产物基线，不把阶段提示修正当成模型一定收敛的证明。
- 正式 Vue 修复成功写入后，连续四次完整同路径同内容重读可在纯读取批次结束、无待写文件且配图满足时交回原验证。新信息、非读取、失败或未知/截断结果打断计数；实际工具照常执行计入预算。此策略不直接成功、不缓存读取、不适用于生成或兼容入口，也不是 REPAIR_NO_PROGRESS 或全工程无变化证明。
- 正式已有Vue应用的普通修改（vue_agent且原始currentArtifact.exists显式为true）也复用成功写入后的预算交验：连续三个完整成功纯读批次，或剩余共享工具达到原12次下一修复预留阈值时，在同批工具全部执行、无待写文件且配图满足后交回构建与审查；无后续修复机会或旧状态缺轮次用4次。原始基线不会因本次写入改变，首次生成及legacy入口不启用。复用阶段私有成功写入标记和批次计数，恢复保留、旧字段保守；普通修改不新增写前READ_STALLED、repairPlan或写后快照扫描。交验不等于成功，可能提前消耗修复机会；保持60工具/三次修复及原公共协议。
- 正式 Vue 修复另在本阶段显式成功写入后，连续三个完整成功纯读批次或剩余共享工具额度触及阈值时交回原验证；尚有后续修复机会用12次阈值和 NEXT_REPAIR_RESERVE，末轮或旧状态缺少轮次用4次和 LOW_TOOL_BUDGET。只在完整批次结束、无待写文件且配图满足时触发，不跳过同批后续工具，因此可能跨过阈值。新文件也占纯读批次，非纯读或未知/截断等结果重置；低额度条件可在写入批次后触发。私有成功写入标记/批次计数阶段重置、checkpoint 恢复保留，不入父图、模型或公共事件；旧检查点缺字段从未触发状态起算。仍60次/三次，不保证下一轮额度足够或直接成功；可能提前消耗一次验证/修复机会。预算诊断仅记录固定原因及全请求/阶段读写计数，不输出源码、路径或参数，节点摘要仍可能落后于异常现场。
- 正式已有Vue普通修改在首次成功写入前，且有效repair_count明确仍有后续正式修复机会时，于完整成功纯读批次结束、无待写文件且配图满足后启用写前保护。连续四次请求前最终消息中已完整可见且未变的读取给一次固定modifyReadFeedback；纠偏后再连续四次可见重复，或剩余共享工具<=12时交回原构建及审查。省略补读不计可见重复但仍计预算；新信息/不完整结果打断连续计数，完整批次执行完才交验，可能跨阈值。私有警告/计数阶段重置、恢复保留、旧字段保守；固定反馈仅临时模型上下文，不入父图/Reviewer/公共事件。首次生成、legacy、正式repair、无后续机会、图片/文件未就绪沿原策略；无新错误码或repairPlan，不声明写入/质量通过，仍可能提前消耗修复机会或发生工作集/上下文失败。固定MODIFY_PREWRITE_*原因沿原安全计数日志；60工具/3修复及正式repairWork边界不变。
- Vue 模型工具历史按两层 JSON 转义字节上界基础限制为 24 KiB。仅已有项目普通修改最近批次为 1 或 2 且最新为完整读取时，较早完整读取可试放至总计 32 KiB，摘要与最新单条仍须先过 24 KiB，实际输入预算不变。优先保留近期完整结果并标记旧结果省略/失效；不得裁剪成半份源码或把模型投影视为持久化历史。最新结果放不下应返回 `VUE_CONTEXT_BUDGET_EXCEEDED`。
- 输入审核仅在 LangGraph 链路生效，默认开启；规则预算检查不得随语义审核开关关闭。通用上下文窗口默认 65536、普通输出 8192、协议预留 4096；应用生成及修复专用 GENERATION_MAX_TOKENS 默认 40960，请求级覆盖并按同额度检查预算，不连带扩大客服/路由/质量审查。供应商须支持，不静默降额或切模型，本地上下文覆盖不是默认；扩容不提高工具历史上限。
- LangGraph 请求只传最近最多六条用户需求（每条最多 1000 个 UTF-16 字符）及最多 2000 字符的初始需求；不要声称传递了全部历史源码或实现了跨请求长期记忆。
- Vue 多 Reviewer 开关默认关闭；真实源码快照最多 24 文件、每文件 12000 字符、总计 60000 字符，不得承诺全项目完整审查。
- 前端不得把完整流式源码逐分片拼接进 Vue 响应式状态；调整生成展示时保留 2000 字符窗口、80ms 刷新上限和终态回源语义。
- 需求整理不得覆盖原始 `prompt`、生成类型、图片意图或技术协议；模型摘要不能提升为系统指令。本地规则必须有版本及来源，生成与修复共用相同准备结果；不得把原文引用校验写成语义忠实性证明。准备状态使用展示帧，只有真正的模型草稿分片才能使旧候选失效。
- 准备诊断默认开启，只在父状态、固定字段日志和可选旁路 trace 中保存状态/原因/耗时/调用标志/大小/可信规则 ID；不得传给模型、子图或公共事件。关闭配置只停止新诊断，不删除旧 checkpoint。异常/取消不因观测而吞掉；完整 checkpoint 仍含业务上下文，不等于脱敏日志。
- `ai_service.orchestration.preparation_evaluation` 默认离线；真实模式必须显式 `--real-model`，每次运行最多 6 次重写，失败也占额度。固定样本位于 `ai-service/evaluation/generation-preparation-v1.json`。评估不生成/发布应用，不把规则匹配或原文摘录覆盖写成页面视觉质量；重复真实运行仍须符合用户授权总量。
- `AI_SERVICE_PROMPT_REWRITE_POLICY` 默认 `always`；可选 `conservative` 为完整识别的已有页面单项修改省去辅助摘要，标记 `skipped/SIMPLE_EDIT`、brief 为 null，不能计为重写成功。原文、输入审核、生成预算、规则和工具边界不变。`rewrite_policy_evaluation` 仅做离线分类和预计调用比较，不调用真实模型；开发/诊断集不得重新称为未见过的独立集，默认策略需有真实产物证据再决定推广。
- 结构化编辑使用可选顶层 `editIntent`，严格四字段并核对 canonical 原文，不能信任 metadata 同名字段。`AI_SERVICE_STRUCTURED_EDIT_ENABLED=true` 默认省去有效单属性编辑的辅助重写，标为 `skipped/STRUCTURED_EDIT`；重写总开关优先。要求已有产物，Vue 还要求有界清单可见页面源码；不代表服务端验证了 DOM 唯一性或产物可构建。前端提交前复核当前 iframe/document/URL、元素连接及唯一定位，保留普通自由输入路径。
- 前端规则开启时，有效顶层结构化意图追加 `structured-edit-scope@1`；当前产物是保留基线，历史需求不作为待补做清单。生成、审查和修复共用准备结果，不能把规则存在视为修改范围已通过验收。PostgreSQL 状态摘要允许可选准备诊断并再次投影。
- 单 Reviewer 使用严格 JSON verdict/issues，最多四条白名单问题；拒绝证据和建议仅作为有界、不可信修复反馈。日志只记录判定、大小、结束原因、问题数和固定问题码，不输出理由正文。正式 Vue 单审查的白名单格式错误默认对同候选纠偏一次，字段过长、空文本及问题数量超限使用固定诊断和定向提示，默认 text，可选 json_object，仍以本地严格校验为准。截断、调用错误和取消沿原路径；旧注入模型布尔兼容不代表真实供应商仍接受裸 PASS。
- `fail_quality` 区分 `ARTIFACT_VALIDATION_FAILED`、构建错误和 `QUALITY_REVIEW_FAILED`，保留原修复预算。`review_diagnostics` 仅留验证子图，按严格白名单投影到 PostgreSQL 状态摘要和节点旁路；只存阶段、判定、阻断数和问题码，非白名单多审查代码映射 UNCLASSIFIED。新候选清空旧诊断，不进入父图/修复模型/公共事件；终态图清理不删除原 TTL 内的摘要，不能据此还原完整 Reviewer 理由。
- 正式 Vue 单审查需显式传入生成类型；适配器只投影原文/有限用户历史、基线、图片、editIntent、准备结果及验证/构建摘要，当前 artifact 为新快照。不要把旧工具源码、规划/格式反馈重新混入审查，也不要因此删除生成/修复的持久化工具历史。单/多 Reviewer 核对组件 props、事件与 v-model；这些提示不是确定性语义门禁，不能据 PASS 声称浏览器交互已通过。
- 产生 `REPAIR_NO_PROGRESS` 的无进展指纹只在验证子图保留。静态原文重复、或 Vue 明确完整的非空源码快照重复时，以该错误提前终止，含 A→B→A；不增加修复/工具预算。Vue 单/多 Reviewer 首轮成功构建后都读取快照，截断快照不得用于源码未变证明。内容变化不是质量进步，快照不是全工程证明；不实现语义去重、自动恢复或 Vue 回滚。
- 正式 Vue 修复的完整工具批次含显式成功 file_write/file_modify 时，经 Spring vue_source_snapshot 比较完整非空文件集合；阶段内重复且无待写文件/配图才交回原验证，不直接成功或产生 REPAIR_NO_PROGRESS。批次标记/指纹仅留在 Vue 子图私有进度，阶段重置、checkpoint 恢复保留，不入模型/公共事件；快照异常及取消沿原路径传播，不额外重试。扫描不计入模型工具预算，但次数受原写入批次预算约束；截断、未知、持续变化或单独删除可能不触发，不保证全工程原子性或交互正确。
- `scripts/acceptance_model_proxy.py` 是本地真实验收设施，默认 dry-run，显式执行默认最多60次；仅用户明确授权不限次数的新一轮可用互斥`--unlimited`与独立null上限账本，不能修改既有有限账本或无授权换账本绕过限制。两模式都发送前持久化预占、失败/取消计数、重启保留及写失败拒绝发送；SSE支持null上限计数差值。不改变生产工具/修复预算。SSE 运行器与浏览器快照只提供观测，不自动证明页面质量；真实结果及未测项见逐轮交接。
- “优化提示”必须使用普通用户能理解的简短文案，并按 HTML、MULTI_FILE、VUE_PROJECT 区分完整产物要求；三类提示都必须保留原有功能、文字、图片和操作方式，禁止残缺结果和额外解释。
- 固定尺寸加载图位于 Flex 容器时必须禁止收缩并保持 1:1 比例，避免长提示文字将圆形挤成椭圆。
- 前端白名单新增control-consistency@2，指导新增控件沿用基础样式及窄屏按钮组间距；原文和结构化单属性范围优先，不是视觉门禁。选择器版本3含中文“电商”，已有准备结果不追补规则，旧规则版本保留。
- 部署封面截图每次独占WebDriver并在finally尝试quit，不恢复虚拟线程ThreadLocal复用。app.screenshot.driver-path优先于原JVM属性和CHROMEDRIVER_PATH，显式错误失败、未配置保留Selenium解析；个人驱动路径不入库。固定阶段耗时不输出URL/路径/异常正文，异步封面失败不撤销部署；OSS键包含独立UUID，禁止同名临时文件覆盖其他封面。关闭失败不等于已强制清理，未新增池、恢复或自动重试。
- Vue 强制构建的必填属性检查之后、锚点检查之前执行可信脚本 --events。仅对完整运行时字面 defineEmits 且显式 inheritAttrs:false 的可支持组件阻断未知自定义监听，返回 VUE_EVENT_CONTRACT_FAILED 进入原修复；默认透传疑似错接只形成有限 Reviewer 提示，不能单独判错。原生事件、动态/类型/展开/attrs、作用域、未知组件及不完整扫描保守跳过，不强制已声明事件必须被监听；环境/协议失败 VUE_EVENT_CHECK_UNAVAILABLE 直接失败。成功摘要组合各项覆盖与跳过原因，不代表完整事件链或浏览器功能通过。
- 强制构建在锚点之后检查可确定同屏的字面重复 ID。VUE_DUPLICATE_ID 进入有限修复，VUE_SOURCE_CHECK_UNAVAILABLE 直接失败。缺失导出仅在 Rollup 诊断匹配可信 AST 证据时附加定向问题，无法取证沿原构建错误。两类 sourceIssues 只在完整有界快照包含两处路径时启用原私有托管修复工作集。
- 事件协议v2独立记录载荷检查计数及最多四条 MISSING_DESTRUCTURED_KEYS 建议（每条最多四键）。仅支持字面对象、最多两跳单参数原样转发、接收函数顶层对象解构；载荷遍历额外支持不遮蔽组件/顶层函数/emitter的单变量 in/of 单标识符循环及直接监听，名称硬门禁仍跳过循环作用域。动态/展开/默认/类型、slot、复杂循环、未知或不完整信息保守跳过。建议只供 Reviewer 核对源码，不直接失败，不视为完整数据流或浏览器证明；Java严格校验v2协议，错误直接失败。
- 正式 Vue 修复首次成功写入前，只对请求前最终模型消息中完整可见且内容未变的读取累计无效重复，四次触发每阶段一次固定纠偏；纠偏后继续四次可见重复且仍未写入返回 VUE_REPAIR_READ_STALLED，纠偏后仅声称完成也失败。投影省略后的补读单独计数，仍执行并计入共享60工具预算。只在完整纯读批次末判断；新信息、非读取、未知/截断结果打断连续计数，同批写入失效旧可见指纹。可见性元数据由适配器局部返回，只留Vue子图私有进度、不进模型/日志/事件，恢复保留、旧字段缺失按未知起算。白名单修复异常出口最佳努力保存固定repair/ERROR计数，沿用verification_history双白名单、36项与原TTL，保存故障不替换原错误、不吞取消。不能将提前停止解释为修复成功或真实模型一定收敛。
- 正式Vue修复取得严格issues及本轮快照安全路径清单后启用repairWork，单/多审查最多4/12问题，按首个未完成问题使用repairPlan(issueIndex,files)，每工作集最多3个清单内文件，整批执行前验证路径和范围。显式成功写入后才能单独completedIssueIndex声明该项待验证或切换同问题工作集；不将声明当验收。工作集完整最新读取必须同时放入24KiB及实际输入预算，否则VUE_CONTEXT_BUDGET_EXCEEDED；连续3个完整纯读批次后须含写操作，每工作集最多一次纯规划，计划错误与JSON错误共享每阶段2次格式纠偏。VUE_REPAIR_PLAN_INVALID/VUE_REPAIR_WORKSET_STALLED保存固定安全repair诊断。工作进度仅留Vue子图，原issues/清单仅验证与修复子图，不进父图/事件/普通日志；缺字段旧checkpoint、无可用结构化证据的硬校验修复及无严格问题/清单沿原路径；可信必填属性结构化证据见下方补充规则。保持60工具/3正式修复及原写后交验策略，可能提前交验；不支持清单外新文件，不把有限快照当全工程证明。
- 新初始化正式repairWork在每个问题首次建立计划前可省略repairPlan，以纯file_read批次在安全清单内最多预读4次依赖；重复/失败也计数，接受批次预占、整批校验后执行，计共享60工具，最后额度纯读仍沿原停滞保护。phase/preReadRemaining供模型，私有pre_read_count阶段/下一问题初始化、checkpoint恢复保留，旧字段缺失不授新额度，不进父图/日志/公共事件。建计划立即关闭该问题预读，不能撤销/换集重新授权，活动集仍最多3文件且写前不换；预读沿原24KiB历史投影，活动集完整结果仍须同时容纳，超限拒绝。末项合法completedIssueIndex直接进入原图片/文件检查及构建/Reviewer，非末项继续下一问题；不接受重复/错误声明、不直接成功。合法响应清除过期repairPlanFeedback；无活动计划的固定反馈说明预读/建计划，原活动集定向反馈不变。沿原公开错误及安全诊断，预读超限用WRITE_REQUIRED_AFTER_READS，不能从旧计数倒推预读现场；首次生成、普通修改、legacy、无严格问题/清单不启用。保持60/3及原公共协议，不能保证依赖足够、上下文可容纳或功能通过。
- 正式工作集计划拒绝按原校验顺序给出16种固定原因，读取停滞另记WRITE_REQUIRED_AFTER_READS；公开错误码与每阶段两次共享纠偏不变。每次仅日志记录固定原因、布尔和有界计数，终止时可选planRejection经双白名单进入repair/ERROR历史；只允许对应错误码及严格字段，不记录路径、参数、源码或Reviewer正文。最后现场留Vue私有进度、阶段重置、恢复保留、接受响应清除，不进模型/父图/公共事件；失败节点最后现场随受控异常保存。观察/保存故障不替换业务错误，取消传播；沿36项及原TTL，无schema迁移，不从新原因倒推旧失败具体分支。
- WORKSET_SWITCH_BEFORE_WRITE使用定向固定纠偏：下一轮省略repairPlan及completedIssueIndex，在repairWork.activePlan.files内完成必要读取和最小有效写入；活动计划持续生效，普通后续轮次省略计划。成功写入后才按原协议声明或换集，不制造无效写入凑资格。TOOL_OUTSIDE_WORKSET另按已接受活动工作集active_write选择写前/写后固定反馈：候选allowedFiles不是当前可操作集合，工具仅属activePlan.files；写前沿用活动集，写后仍按原声明或显式同问题换集协议。被拒turn的局部计划不作为依据，不回显路径/参数/源码，不新增日志字段。其他拒绝保持通用反馈，原比较/范围/格式纠偏规则不变，共享60工具及三次正式修复，不将提示存在视为真实收敛证明。
- 验证子图私有 verification_history 最多 36 项，仅固定轮次/阶段/判定/错误码/工具计数/问题码，经两次白名单进入 PostgreSQL JSONB，后续缺字段节点保留已存历史，同轮同阶段重放替换。沿用原 TTL，无 schema 迁移，不入模型/父图/公共事件；不保存理由正文或源码路径，不能还原完整 Reviewer 意见。修复内异常现场可能晚于最后摘要，预算日志补充固定原因和计数。
- 单 Reviewer 解析错误以固定 outputReason 区分截断、响应大小、重复键、JSON、schema、判定组合、反馈大小和未分类。仅 quality_review/ERROR、两种原解析错误码及零问题记录允许该字段，INCOMPLETE必须严格配对；正常日志为NONE。节点原样失败前最佳努力保存状态摘要，普通保存/日志失败不覆盖原错误，取消传播；不新增完成事件、自动重试或修复，不保证异常图检查点或数据库故障下留痕，多Reviewer不变。不得由新增分类倒推历史未保存正文的具体格式错误。
- 不大面积重写历史乱码注释，不进行无关重构。
- 不提交生成文件、日志、下载产物、`.venv`、`.env` 或 `projects/`。

### Git 提交、分支与 PR

- 涉及代码、测试、配置、文档或其他应版本化文件的新增、修改、删除，完成必要验证后必须提交 Git，不能只留在工作区。只提交本轮范围内的变更及必要配套文件，除非用户明确要求收录已有改动；后端与前端分别在各自仓库提交。密钥、个人配置、生成产物与验收日志仍不得提交。
- 每轮优化开始前确认目标基线及工作区状态，从约定的基线创建独立的 `codex/<本轮主题>` 分支；不得直接在目标分支修改，也不得复用前一轮优化分支。保留用户未授权纳入的工作区变更；若确需依赖尚未合并的上一轮，明确记录分支依赖和 PR 目标，避免把无关提交带入本轮。
- 提交信息使用中文并遵循 Conventional Commits：`type(scope): 中文说明`，例如 `fix(ai): 修正Vue补丁纠偏`、`docs(repo): 更新Git协作规则`。按可独立评审的目的拆分提交；提交前审查暂存差异并运行 `git diff --cached --check`，提交后检查 `git log`、`git status`，交付时报告分支、提交哈希和实际验证结果。若验证或提交受阻，说明原因和未完成项。
- 本轮分支完成并验证后，将推送和 PR 作为后续独立步骤；按用户确认的远端和目标分支发起 PR，说明改动、验证及剩余风险。不得绕过 PR 直接合并到目标分支；未获得相应授权时，不擅自推送、创建 PR 或合并。

## 工具边界与安全

`InternalAiToolsController` 当前提供目录/文件读写修改删除、图片搜索、产物上下文/校验/发布、项目构建及 Vue 源码快照。所有调用必须通过 Bearer 认证，携带 `requestId`、`toolCallId` 和 `appId`；文件操作使用固定应用沙箱和相对路径，并禁止绝对路径、目录穿越和删除受保护文件。只有目录/文件工具及图片搜索对模型开放，其他能力由工作流调用。`vue_source_snapshot` 瞬时读取，不写 Redis 成功结果缓存。

内部工具幂等状态和成功结果通过 Spring Redisson 保存在 Redis，作用域为
`appId + requestId + toolCallId`，支持跨 Spring 实例共享；文件系统操作与 Redis
状态写入并非同一事务，因此 `RUNNING` 和写回失败仍按不确定状态处理，不承诺严格 exactly-once。

HTML 和 MULTI_FILE 发布使用 `VersionedArtifactStore` 保存不可变 release、manifest、请求墓碑和活动指针；它与上述内部工具调用结果缓存不是同一套幂等机制。不要把版本发布幂等误写成工具网关已经实现 Redis 幂等。

新静态发布协议的权威活动指针在 MySQL `generation_active_artifact`，提交历史在 `generation_publication`；`.current` 只是兼容镜像。启用 `.db-pointer-enabled` 的项目在数据库不可用时失败关闭，不回退旧文件指针。最终激活必须核对请求仲裁与当前代际，不能仅凭 Redis 租约授权。新协议暂未自动清理 release；不得沿用旧文件协议的清理逻辑删除其他代际版本，也不得手动删除启用标记或重置代际记录。

## 生成任务、心跳与恢复边界

- `/api/apps/chat/gen/code/task` 查询任务台账；只允许现存应用所有者查询本人任务，省略 requestId 返回最近未过期记录。终态查询窗口为 30 天，无物理清理调度。
- 台账覆盖 Python AI 的三种生成类型；记录执行状态、稳定错误码和时间，不保存提示词、源码或凭据。MySQL、Redis、文件系统之间没有跨资源事务。
- 查询分别展示 `executionState`、`leaseState`、`publicationState` 与 `heartbeatState`，不是原子快照；`COMMITTING` 不等于发布，`COMMITTED` 不等于当前活动版本，Vue 返回 `NOT_VERSIONED`。
- 随机执行所有者只登记本实例已确认插入的任务。独立调度器每 15 秒按 owner/token/当前代际续写心跳，数据库观测期限为 90 秒；不扫描 RUNNING 行自动认领。
- `LIVE/EXPIRED/SUPERSEDED/UNKNOWN/TERMINAL` 只用于心跳观测。过期不改执行终态、不触发取消或恢复；原所有者真实终态仍可条件落账。取消请求与浏览器断开不提前结束心跳，需等待引擎真实终态。
- 取消与静态提交资格由持久化仲裁决定，取消时间不代表引擎副作用已停止；Redis 不可用时没有新增离线取消入口。
- 生产恢复调度、执行认领、Python 自动续跑与 SSE 重连未实现。不得根据 RUNNING、EXPIRED、无锁或测试中的 `ainvoke(None)` 自动恢复。

## API 与响应规范

Spring 对外接口使用统一响应：

```json
{
  "code": 0,
  "data": {},
  "message": "ok"
}
```

接口路径需叠加全局 `/api` 前缀。Python 内部接口不使用 Spring `BaseResponse`，其模型位于 `ai-service/src/ai_service/api/schemas.py`。

## 数据库

- 初始化 SQL：`sql/init_database.sql`
- 增量 SQL：`sql/alter_*.sql`

已有库升级生成链路时，依次执行 `alter_generation_task.sql`、`alter_generation_fencing.sql`、`alter_generation_arbitration.sql`、`alter_generation_execution_heartbeat.sql`；新建库的 `init_database.sql` 已包含这些结构。Spring 不自动迁移，缺少结构时在模型调用前失败关闭。升级前排空旧实例执行，统一切换支持数据库指针的版本；不能直接混跑旧协议实例或直接回退旧代码。具体回滚与数据核对见 `doc/generation-task-ledger.md`。

做数据库修改时检查实体、表字段、Mapper、Service、VO 聚合、默认值、索引、逻辑删除、审核状态和时间字段。Python AI 服务不得直接连接业务 MySQL。

客服 B0b 使用 `customer_service_knowledge_publication_state`、不可变 publication 与 alias outbox，现有知识库须先完成 v2，再停写排空、备份并执行 `alter_customer_service_knowledge_publication.sql`，随后维护 bootstrap。两端 publication 开关默认关闭；持久启用后不得关闭配置回到旧 alias 权威，数据库/API 不可用失败关闭。管理员变更与发布共用 epoch 锁，发布原子核对 task owner/claim、锁定 lease 当前行和目标文档身份；候选不改源，alias 仅镜像且无 CAS，周期对账修复迟到覆盖。

正式 RAG 在模型前后复核请求快照，变化丢弃回答及引用且不自动重试模型，最后复核后仍有撤销竞态。普通读取不下载全库向量，完整向量回读用于构建/源复制/显式验收；publication 和失败候选尚无自动 GC。实际 f32 JSON 上限检查可能发生在 INDEX Embedding 之后，不宣称失败均免费。迁移、恢复和兼容边界见 `doc/customer-service-knowledge-publication-migration.md`，本轮真实部署状态只看逐轮交接，不将设计或隔离测试冒称在线验收。

`knowledge_capacity --live`只读分页发布事实和本命名空间候选；`--measure-json`才下载有界行测JSON字节，每集合64MiB/总计256MiB，不代表磁盘占用。CURRENT/HISTORICAL_FACT/NO_OBSERVED_FACT均不构成删除授权或无引用证明；观测不核验任意在途读/未知提交。进程级MySQL测试使用随机schema和子JVM直接退出，Milvus故障测试使用随机alias和独立迟到写进程，不能据此宣称完整双服务网络故障演练通过。

## 测试策略

- AI 质量治理的统一检查命令为仓库根目录 `python scripts/quality/check.py`。Python 历史故障优先增加最小失败输入和可重复断言，补入 `ai-service/tests/vue-regressions.txt` 并同步交接索引。该清单仅放 pytest 节点名，不写注释。发生关键跳过时排查依赖，不用放宽检查替代验证。独立前端改动仍在其仓库按对应命令验证。

Java 改动：

```powershell
.\mvnw.cmd test -Dtest=ClassNameTest
mvn clean -DskipTests compile
```

Python AI 改动：

```powershell
cd ai-service
uv run python -m compileall -q src
uv run pytest
uv lock --check
```

Python 常规测试使用 Fake/注入式 Provider，覆盖鉴权、健康检查、三类生成、子图状态边界、静态文本流、Vue 工具循环及上下文预算、输入审核、有限修复、取消、checkpoint 降级、工具契约、客服 RAG/ETL 和旁路追踪。常规离线测试不能替代真实模型、文件构建或完整 SSE 验收。

真实资源测试均需显式 opt-in，先阅读对应夹具，使用隔离数据；不要为文档更新默认开启：

| 场景 | 开关 | 测试入口 |
| --- | --- | --- |
| PostgreSQL 生命周期/子图跨连接恢复 | `AI_SERVICE_POSTGRES_INTEGRATION=true` | `tests/test_postgres_checkpoint_integration.py`、`tests/test_postgres_subgraph_integration.py` |
| Redis 工具幂等多实例 | `AI_REDIS_INTEGRATION=true` | `ToolInvocationIdempotencyRedisIT` |
| MySQL/Redis 任务、仲裁、心跳与发布 | `AI_TASK_INTEGRATION=true` | `GenerationTaskResourcesIT` |

PostgreSQL 连接读取 Python Settings；Java 任务夹具只接受本地回环地址的业务库 `yu_ai_code_mother` 与 Redis database 1。真实资源测试里的模型/工具仍可能是 Fake，不能写成完整端到端通过。命令与限制见 `ai-service/README.md`、`doc/generation-task-ledger.md`。

Python checkpoint 已使用独立 PostgreSQL 数据库；Spring 工具幂等仍使用 Redis database 1。长期记忆未启用，不要把 checkpoint 表当作 `PostgresStore` 或跨请求知识库使用。

AI、截图、OSS、邮件、浏览器驱动和真实模型测试可能依赖本地环境、网络、密钥或 Chrome。无法运行时必须说明失败命令和直接原因。

前端改动：

```powershell
Set-Location D:/VibeForge/yu-ai-code-mother-frontend
node --test --experimental-strip-types tests/optimizePrompt.test.ts tests/generationStreamProgress.test.ts tests/previewRefreshCoordinator.test.ts
npm run type-check
npm run build-only
```

当前前端测试覆盖 2000 字符尾部窗口、80ms 合并刷新、终态刷新与销毁、三类简短优化提示、图片保护和单次预览刷新。真实模型生成仍需在 Spring、Python 和前端都可用时单独验收。

## 交付前检查

- 准备跨服务故障设施 `ai-service/tests/prepare_http_fault_runner.py` 只用于随机schema/alias：真实HTTP BEGIN/COMPLETE成功后丢响应、Python授权后/Embedding返回后os._exit(79)，重启核对不新增Fake调用及原head。测试计数非供应商计费；不部署测试路由、不据此声称长期暂停、事务中途退出或自动恢复已实现。

- 管理员GET `/api/admin/customer-service/knowledge/{id}/tasks/{taskId}/prepare-execution`按任务主键及文档归属无锁查询，只投影状态、固定原因与UTC观察时间/期限，不读receiptJson/执行身份、不改记录或触发恢复。COMPLETE只代表登记完成；UNKNOWN不授权接管；NOT_REGISTERED不证明未计费。数据库不可用返回错误，不能伪装无记录；损坏状态投影INVALID/UNKNOWN。

- INDEX+prepareAnchor首次计算经Spring/MySQL prepare_execution仲裁；每个Python请求随机executorId，BEGIN只首次granted=true，同executor重传不重授。300秒仅观察UNKNOWN、不接管；完整Milvus候选恢复仍验收并受当前lease/epoch约束。正式入口无仲裁失败，缺表启动拒绝；升级停写排空备份执行alter_customer_service_knowledge_prepare_execution.sql。无anchor/DELETE/REBUILD/供应商重试不在计费仲裁保证内，不宣称exactly-once。

- 客服INDEX prepare请求可选prepareAnchor；Spring首次发送前持久化context/operationId/fence到customer_service_knowledge_prepare_anchor，不保存proof/URL。Python确定性候选完整验收后，在新lease下重解析原文/核对规范行再复制向量；缺失/半写/损坏/身份漂移不自动重算，需新INDEX任务。缺表在publication模式启动拒绝，升级先停写排空备份并执行alter_customer_service_knowledge_prepare_anchor.sql；不新增GC、claim自动接管或计费exactly-once。

- 每轮优化结束必须用文字向用户说明本轮改动、优化原因、原问题的具体触发场景、验证与限制，以及下一轮建议、原因和仍可能失败的场景；同时更新真实验收交接文档，不能只交付哈希或链接。
- 客服 RAG 的逐轮交接入口为 `doc/customer-service-rag-rounds-handoff.md`：每轮追加“问题与证据、方案取舍、触发/判断/流程/模块、边界与故障、离线及真实验证、提交/部署状态、下一轮同格式说明”；失败与未测项保留，不用新成绩覆盖历史证据。已开始的下一轮需明确本轮验收范围，不把完整 B0b 或质量候选当作已经完成。
- 每轮还必须解释优化如何实现：触发条件、判断依据、处理流程、关键模块、选择理由及不适用场景。涉及多个可行方案时先向用户说明差异、收益、代价与推荐理由，等待确认再改生产行为；可先完成只读调查和方案文档。

- 运行 `git status --short`，只提交任务相关文件；保留用户未跟踪文件。
- Java 改动至少执行干净编译和相关测试。
- Python 改动执行 compileall、pytest 和 `uv lock --check`。
- 跨服务接口变更同步检查 Java 事件适配、Python schema、README 和设计文档。
- 任务/发布修改同步检查台账、代际、仲裁、心跳 Mapper XML、迁移 SQL、活动指针解析及迟到回调；不得把心跳期限当成恢复授权。
- 前端流式或预览改动同步检查累计字符数、2000 字符上限、80ms 刷新、停止/失败/卸载、聊天记录回源和单次预览刷新。
- 后端与前端是独立 Git 仓库，分别运行 `git status --short`，分别提交；不得把前端既有 `package-lock.json` 修改混入无关提交。
- 配置改动检查真实密钥、个人路径和生产地址。
- 代码生成链路改动检查三种生成类型、事件顺序、修复上限、取消和工具调用。
- 使用 `git diff --check` 检查空白错误。
- 仅文档修改时核对路径、命令、配置默认值与源码事实，无需仅为文档重跑真实模型或真实资源测试；明确记录未执行的运行验证。
- 不声称 Docker、真实模型或端到端流程通过，除非本轮确实执行并记录结果。

## 相关文档

- `ai-service/README.md`：AI 服务完整中文使用说明。
- `doc/ai-service-startup.md`：AI 服务详细启动和联调说明。
- `doc/ai-service-langchain-langgraph-refactor-design.md`：重构方案设计。
- `doc/ai-service-phase-one-handoff.md`：第一阶段重构交接说明。
- `doc/generation-task-ledger.md`：生成任务台账、代际、持久化仲裁、执行心跳、升级及回滚边界。
- `doc/ai-service-subgraph-refactor-handoff.md`：当前子图架构、恢复测试与真实验收边界。
- `doc/generation-preparation-phase-one-handoff.md`：后台需求整理、前端辅助规则与第一期改造交接。
- `doc/knowledge/product/README.md`：产品知识库与评估说明。
- `doc/generation-preparation-evaluation-handoff.md`：需求准备诊断、对照工具、选择规则优化与真实小样本结果。
- `doc/generation-rewrite-policy-handoff.md`：可选保守重写策略、独立样本结果、启用与回退边界。
- `doc/generation-structured-edit-handoff.md`：可视化单属性编辑、三端契约、重写跳过与验收边界。
- `doc/generation-structured-edit-acceptance-handoff.md`：三类应用有限真实验收、60 次硬额度、PostgreSQL 诊断兼容修复、结构化编辑范围规则与未覆盖项。
- `docs/superpowers/specs/2026-09-21-bounded-streaming-simple-prompts-design.md`：有限流式窗口与简短优化提示设计。
- `docs/superpowers/specs/2026-09-21-circular-preview-spinner-design.md`：预览加载图正圆修复设计。

## 给后续 Agent 的建议

- Vue 生成、普通及托管修复提示共用页面 ID、父子标题和图表数据一致性约束。Reviewer 在可见源码上核对同屏渲染、引用及实际数据。真实修复方案与验收见 `docs/vue-commerce-dashboard-repair-handoff-20261126.md`。

- 正式Vue修复在严格问题/安全清单有效且模型提供repair_patch能力时优先走托管补丁，OpenAI兼容适配器已支持。Vue子图固定逐问题select（1至4个唯一清单内读取）→网关读取→patch（最多12条精确替换、两个已读文件）→整批校验/逐文件file_modify→成功后推进已尝试项→原构建/Reviewer；模型不再返回工具、计划或完成声明。old须非空、顺序应用时唯一匹配，每个文件须实际变化；用读取全文作oldContent，失败不执行非法批次首项，写入非显式成功停止，不能声称多文件原子性/并发CAS/Vue回滚。全部读写计60共享工具/3次修复，读前保留写额度、写前校验预算、完整补丁批次后沿原12/4预留与图片边界交验。当前问题及有限业务白名单进入模型，历史不删；补丁仅投影当前问题的连续完整读取批次，完整工具历史仍原样持久化。选择阶段复用快照的有界源码大小估值，成功读写后更新。选中文件的已知估值加最小工具封装超过上限时，整批在读取前以 READ_SET_TOO_LARGE 退回当前问题重选，消耗原格式纠偏额度。未知大小只计封装，最终仍以真实读取判定。发送补丁模型前同时检查24 KiB两层转义及实际模型输入预算，固定日志区分两项上限及读取不完整，不输出源码、路径、需求或Reviewer正文。私有阶段/游标/源码只留Vue子图，稳定工具ID及检查点恢复保留，旧checkpoint缺托管状态沿旧循环，不执行中降级。错误共享原每阶段两次格式纠偏，沿VUE_REPAIR_PLAN_INVALID/VUE_REPAIR_WORKSET_STALLED及原安全摘要，不保存自由错误正文；取消传播。无结构化证据、legacy、首次生成、普通修改及无可选能力注入模型保留旧repairWork/工具协议，原兼容规则不代表生产正式修复仍要求模型计划/声明。自动推进不证明问题修好，有限文件/预算/补丁仍可能失败。

- 可信必填属性失败的project_build可选componentIssues最多4个file/component/prop，由Java严格解析的既有检查器证据产生。Python仅在有效证据和本轮完整非空安全快照清单下复用repairWork；按调用文件首次出现顺序合并完整属性证据，600字符上限按完整条目拆分，不合并不同调用文件/Reviewer问题，每项仍须有效写入和声明再验证。不从自由错误文本猜路径，结构化证据不进父图/公共事件。旧结果、其他构建错误或不完整清单沿原路径，快照异常及取消传播。工作集首次写入前会耗尽剩余工具的纯读批次按原停滞协议拒绝，复用两次纠偏，沿用60工具和默认三次修复。Java/Python同步部署，清单不是权限或全功能证明。

- Vue事件协议v3严格14字段，新增argumentChecked/argumentSkipped/argumentAdvisories；有限直接父子、零形参普通函数、同事件全部来源均为最多80字符字符串（emit两参数、最多32来源）可产生IGNORED_LITERAL_VARIANTS，最多四条且只输出固定类别和位置。eval、循环重绑定、arguments/this、嵌套/动态/类型/不完整等跳过；不改变原对象载荷与名称门禁。合法忽略可能正确，仅供Reviewer核对实际目标或状态，不能直接阻断。Java和可信脚本同步部署；生成/修复逐问题核对调用链，不把完成声明当成功，不擅加支付订单范围。

- 先使用 `rg` 搜索实际调用链和配置，再改代码。
- 先区分当前实现、设计目标和历史实验代码。
- 小范围修改优先，不删除或恢复用户未明确要求的文件。
- 遇到外部依赖失败时记录证据，不假装验证通过。
- 跨 Java/Python 修改时列清接口、配置、测试和回滚影响。
- 保持中文业务文档和注释风格；Java 包名、Python 模块名和配置键使用既有英文命名。

- Vue 托管补丁整批写前经非模型工具 vue_patch_validate 检查候选有限语法；固定诊断复用原两次格式纠偏，不增加60工具/三次修复。检查不可用直接 VUE_PATCH_CHECK_UNAVAILABLE；不写候选入工程/Redis/公共事件，不宣称宏/模块/数据接口或浏览器通过，无多文件事务或回滚。

- 正式首次Vue生成以私有dependency_sources保留本阶段明确成功file_write/完整file_read全文；src安全Vue/JS/MJS/TS，每文件12000字符/48000字节、24文件/60000字符，修改/删除/未知先失效。生成适配器将整份依赖源码与工具历史合计限制为24KiB并检查实际输入预算，最新工具优先、共享模块/组件次之，省略标记不作契约；必要补读走原工具额度。有限pendingFiles/nextWriteFiles角色排序只是建议非拓扑门禁。工作集checkpoint恢复、出口清空，不入父图/Reviewer/公共事件/普通源码日志，原工具审计不复制写源码。普通修改、repair、legacy及旧字段缺失保守关闭；不新增模型调用/工具、不改60工具三修复，不把源码可见称为语义或浏览器通过。
- 首次生成依赖失效比较保守识别点段、反斜杠、大小写及Windows尾点/空格；不放宽安全收录路径。后续同身份操作使旧读取仅在模型投影中失效，不改审计、不从历史复活旧证据，也不保证外部并发变化可见。
- 正式首次Vue生成新阶段在非空filePlan全路径本阶段明确成功写入、后续同身份失败写/修改/删除已失效确认、图片就绪且repair_count明确仍有正式修复机会时，连续四次请求前最终消息中完整可见未变的读取可在完整纯读批次末交回原构建/Reviewer。可见性含预算投影实际保留的依赖全文，不含省略文件；新信息/非读取/失败/截断/未知重置，写入失效同批旧指纹，实际工具照执行计60预算。私有启用/确认/计数阶段初始化、checkpoint恢复，旧字段关闭，不入父图/模型/公共事件；固定INITIAL_VISIBLE_READ_LIMIT计数日志。同一资格下，任一整批结束剩余共享工具1–12次可用固定INITIAL_NEXT_REPAIR_RESERVE交回原构建/Reviewer，无需纯读或重读；同批读写都执行，已满足资格时跨线通常剩11/12，晚满足可更少，0不触发。未写完、图片未就绪、无修复机会或缺证据沿原路径；不新增私有字段，不增加三次修复，不直接成功或证明全工程无变化。普通修改/repair/legacy沿原策略，离线重放不能证明真实调用成本或质量改善。
- 前端规则选择器版本4增加responsive-containment@1，指导授权范围内Grid/Flex子项收缩、图表/表格局部滚动及根宽实测；旧准备结果不追补，原文和structured单属性范围优先，不是视觉门禁，不据规则或Reviewer PASS声称窄屏通过。
- Vue重复ID可信脚本仅新增放行静态事件与原生input/select/textarea无参数v-model，不放行结构/动态/展开/组件模型或插槽子树；内容覆盖属性归一化，内建及导入名称歧义保守跳过。内部--ids v2记录checkedNodes/skippedSubtrees/truncated/固定reason，Java严格校验并组合有限构建摘要，旧v1兼容、网关sourceIssues不变，VUE_DUPLICATE_ID沿原有限修复；不能把零问题或计数当全页面证明。生成/单多审查/修复共用列表功能所有权指导，允许独立列表及显式受控多入口，不凭同名或假设独立挂载拒绝，仍须实际源码及浏览器证据。
- Vue生成/普通及托管修复/单多审查共用有限布局指导：局部滚动中的绝对定位辅助文字须核对实际包含块与裁切链，不能一律要求relative或用根hidden掩盖；共享样式按实际加载与有效选择器核对，类名可仅作语义钩子，纯卡片外观不作为阻断依据。指导不保证Reviewer遵循，不新增生产浏览器门禁、规则版本或预算。scripts/lib/vue-layout-probe.mjs仅供显式本地验收，记录根宽、LTR/RTL局部滚动及裁切线索并还原滚动；末控件horizontallyInside不证明可点击或未受祖先裁切，AX夹具不证明完整读屏。真实结果与剩余数据不一致见docs/vue-scroll-containment-handoff-20261127.md。
- Vue数量指导仅核对同一订单完整同口径明细，件数优先sum qty，种类依业务定义，items可能是数组；正确静态常量/上游汇总不因未重复计算被重构，运费优惠退款合法、分页总数不与当前页机械比较。原文/单属性范围优先，缺失截断不猜，不为凑数更改明细金额文案。生成/普通及托管修复/单多审查共用提示，不是数据硬门禁或模型识别保证。多审查验证节点复用vue_review_context白名单，保留基线/editIntent/素材及有界原始历史，排除工具/规划；基线字段本身未新增大小裁剪，沿原实际输入预算拒绝超限。样本26显示数量已正常业务修复且数据模块未变，但最终Reviewer仍漏检旧缺陷；新样本29工具58/60、重复读40，未保证收敛或充足修复预留。见docs/vue-quantity-consistency-handoff-20261127.md。
- 正式首次Vue依赖投影在保障最新工具后，于原24KiB及实际输入预算内尽力保留最近完整批次的较早完整未失效读取，再选其他依赖；同身份同全文的读取/依赖只发送一份。omittedFiles以最终依赖区和完整工具结果共同计算，历史恢复后不重复标作省略；预算试放和最终消息使用同一口径，内容不同、失效、未知或截断不算已提供该版本。latest_batch_size仅在完整批次末更新、初始化归零、checkpoint恢复，旧字段缺失/非法大小回退原最新单结果策略；latestBatchSize只供投影消费，不入最终模型消息/父图/Reviewer/事件。较早结果装不下仍整份省略，最新结果装不下仍失败，完整审计不改。不能保证整批可见或补读收敛，不改变60工具/三次修复、四次可见重读交验或普通修改/repair/legacy。新基线30明确复现42读中37省略补读，不能反推旧29逐轮原因；本轮证据见docs/vue-latest-batch-context-handoff-20261127.md。
- 普通 Vue 修复（无 `repairWork`）在 `build.built=true` 且有 `qualityReview.repairFeedback` 时默认使用完整渲染证据指导；仅本地消息投影报 `VUE_CONTEXT_BUDGET_EXCEEDED` 才换成精简指导并按原预算重新投影一次。候选、反馈及最新完整读取不截断；不增供应商调用、不放宽预算；仍超限沿原错误。构建失败、工作集和托管补丁等路径不变。
- 首次生成非空filePlan无pendingFiles且latestBatchSize有效时，保护最新结果及完整最近批次后，在最近6条结果中额外优先试放最多2条前批完整未失效读取，再按角色选依赖。不裁剪读取、扩大24KiB/实际输入或改持久化工具历史，旧字段无效保守关闭；可挤出其他可选依赖，不保证实际补读减少、验证通过或修复成功。
- 正式已有 Vue 普通修改的模型投影压缩已失效读取摘要，最近整批完整读取按上述关联读取例外与实际输入预算优先保留；不裁剪审计历史或源码。写前具备后续修复机会时，连续两批完全由已知省略的同路径、同内容补读组成则提醒，提醒后再连续两批交回原构建/审查。新信息、未知、失败或混合批次不累计，12 次预留及原可见重复保护不变。新托管修复 select 必须声明 `readFiles` 子集内的 1–2 个 `writeFiles`，读前留足全部写额度，patch 在语法检查和写入前验证精确覆盖；旧检查点缺字段沿旧契约。两次纠偏、60 工具、三次正式修复及公共协议不变，不自动裁剪或拆分多文件补丁。

- 已有 Vue 普通修改的标题线索仅适用于原文含“标题”、最新完整读取和最近省略读取两条合计超过历史硬限的情况。仅在两个预算都允许时附加一条不可信静态文字，不替换完整结果、不计入全文可见，不能据此猜写或推断运行时显示。见 docs/vue-heading-localization-20261228.md。
