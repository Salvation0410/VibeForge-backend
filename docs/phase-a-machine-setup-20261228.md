# VibeForge｜换机、环境与启动手册

> 换机先读[当前总交接](ai-quality-handoff.md)与[阶段 C 本机复现](vue-functional-regression-20261229.md#本机复现)。下文的 ZIP、阶段 A 分支与分店实验属于历史流程，固定浏览器回归无需这些材料。

2026-12-28 · Windows 10/11 · PowerShell 7 · 后端 63adaf8、前端 0358446。启动成功后按[阶段 A 交接](phase-a-agent-handoff-20261228.md)继续。

## 1　从旧电脑带走什么

**继续开发及分店实验**只需交接 ZIP、GitHub 仓库权限、模型服务凭据。可新建业务库、checkpoint 库和内部令牌。ZIP 只含两份文档、合成夹具和长链路脚本，不含仓库、账号、密钥、依赖、用户项目或账本。

**保留原账号、历史应用及旧书店实验**需暂停旧机生成、部署与数据写入，备份同一时点的 MySQL 业务库、后端 tmp/code_output 和 tmp/code_deploy，保留相对目录及应用 ID。另核对自定义目录与 OSS 权限。可用 MySQL Workbench 导出含结构和数据的 yu_ai_code_mother 自包含 SQL 文件，再在新机隔离空实例恢复并核对记录。Redis 可重新登录，旧 PostgreSQL 记录如需留档另行备份，不保证恢复进行中的任务。备份加密传输，新机验收前保留原件。

| 不随 Git 迁移 | 处理 |
|---|---|
| ai-service/.env、src/main/resources/application-local.yml | 通过安全渠道迁移并改地址与账号，或按第 4 节重建。不要放在交接 ZIP |
| tmp/editfmt、tmp/localize-a、tmp/caprun | 原实验脚本、夹具、日志需另备份。精确重跑需对应历史工程和代码。有限账本只读归档 |
| .venv、node_modules、target | 在新机按锁文件重建 |

## 2　安装与克隆

| 组件 | 用途与检查 |
|---|---|
| Git、PowerShell 7 | 两个仓库独立克隆。GitHub 登录需有仓库访问权限 |
| JDK 21、Maven 3.9.x | 配 JAVA_HOME 和 PATH。mvn -v 应显示 Java 21。此提交未跟踪 mvnw.cmd |
| Python 3.12.x、uv | 项目限定 3.12，旧机与 CI 使用 uv 0.12.16。质量脚本需要 python 命令 |
| Node.js 22、npm | 旧机 22.14.0 和 11.17.0。Spring 启动终端也须能使用 node 和 npm |
| MySQL 8、Redis、PostgreSQL 16 | 业务、会话与锁、checkpoint。Redis 和 PostgreSQL 可用 Docker Desktop 的 Linux 容器 |
| Chrome、匹配的 ChromeDriver | HTML 烟测和部署截图。便携实验另装 Playwright Chromium |

~~~powershell
git --version
java -version
mvn -v
python --version
uv --version
node -v
npm.cmd -v
mysql --version
~~~

路径可整体替换。已有仓库先检查 git status -sb，跳过 clone。前端远端实际拼作 **fronted**。

~~~powershell
New-Item -ItemType Directory -Force D:\VibeForge | Out-Null
Set-Location D:\VibeForge
git clone -o github -b dev https://github.com/Salvation0410/VibeForge-backend.git yu-ai-code-mother-pythonAIOnly-version
git clone -o github -b dev https://github.com/Salvation0410/VibeForge-fronted.git yu-ai-code-mother-frontend
Set-Location .\yu-ai-code-mother-pythonAIOnly-version
git log -1 --oneline
git -C ..\yu-ai-code-mother-frontend log -1 --oneline
~~~

将交接 ZIP 解压到独立目录。按相对路径把 tmp/phaseA 放到后端根目录，确认 tmp/phaseA/long.py 存在。两份 docs 文档可在解压目录直接读，避免覆盖仓库文档。以下未另说明的命令从后端根目录执行。

## 3　启动数据服务

旧电脑启动的 MySQL 不会迁移。新机先启动 MySQL 8 并检查监听。现有可用服务无需重建。

~~~powershell
Get-Service -Name '*mysql*' -ErrorAction SilentlyContinue
Get-NetTCPConnection -State Listen | Where-Object LocalPort -In 3306,6379,5432,8123,8000,5173
~~~

**仅新空库**，在后端根目录执行 mysql -u root -p --default-character-set=utf8mb4。进入 mysql> 逐条执行，出现错误先处理。

~~~sql
SOURCE sql/init_database.sql;
USE yu_ai_code_mother;
SOURCE sql/alter_customer_service_knowledge.sql;
SOURCE sql/alter_customer_service_knowledge_task7.sql;
SHOW TABLES;
SHOW COLUMNS FROM generation_task;
EXIT;
~~~

**已恢复旧库**跳过以上初始化。Spring 不自动迁移，按 doc/generation-task-ledger.md 和实际版本核对增量脚本，勿盲跑全部 alter。应用账号需有业务库权限。

**缺少 Redis 或 PostgreSQL** 时，可在 Docker Desktop 启动后按需执行以下一次性命令。端口仅绑定本机。先在密码管理器生成并保存随机长字母数字密码。仅用于可信开发环境，容器管理者可读取容器环境变量。

~~~powershell
docker run -d --name vf-redis -p 127.0.0.1:6379:6379 -v vf-redis-data:/data redis:7
$env:POSTGRES_PASSWORD = Read-Host '新 PostgreSQL 密码' -MaskInput
try {
  docker run -d --name vf-pg -p 127.0.0.1:5432:5432 -e POSTGRES_USER=yu_ai_checkpoint -e POSTGRES_DB=yu_ai_checkpoint -e POSTGRES_PASSWORD -v vf-pg-data:/var/lib/postgresql/data postgres:16
} finally {
  $env:POSTGRES_PASSWORD = $null
}
docker exec vf-redis redis-cli ping
docker exec vf-pg pg_isready -U yu_ai_checkpoint -d yu_ai_checkpoint
~~~

期望 PONG 与 accepting connections。下次开机用 docker start vf-redis vf-pg。原生 PostgreSQL 则创建 yu_ai_checkpoint 登录角色及其同名数据库，授予建表权限。Redis 默认使用逻辑库 1。

## 4　配置服务

~~~powershell
if (-not (Test-Path src/main/resources/application-local.yml)) {
  Copy-Item src/main/resources/application-local.example.yml src/main/resources/application-local.yml
}
if (-not (Test-Path ai-service/.env)) {
  Copy-Item ai-service/.env.example ai-service/.env
}
git check-ignore ai-service/.env src/main/resources/application-local.yml
~~~

确认两个私有文件均被忽略。只编辑副本。Spring 默认 local，不自动读 Python 的 .env。用密码管理器生成高强度共享令牌，三处完全相同。模型 API Key 单独填写。

| 位置 | 设置 |
|---|---|
| Spring 的 spring.datasource | url 为 jdbc:mysql://localhost:3306/yu_ai_code_mother，username 和 password 使用本机业务账号 |
| spring.data.redis | localhost、6379、database 1，按实例设置密码 |
| spring.mail | 保留 host 和 username 等结构。邮箱注册验证码需要真实 SMTP 及授权码 |
| ai.service-url、ai.token | http://localhost:8000 和共享令牌，可在私有 YAML 填写或设置样例引用的环境变量 |
| Python 的 AI_SERVICE_INTERNAL_BEARER_TOKEN、AI_SERVICE_SPRING_GATEWAY_BEARER_TOKEN | 两项与 Spring ai.token 一致 |
| AI_SERVICE_SPRING_GATEWAY_BASE_URL | http://localhost:8123/api/internal/ai-tools |
| AI_SERVICE_MODEL_API_KEY、AI_SERVICE_MODEL_BASE_URL、AI_SERVICE_MODEL_NAME | 有效供应商密钥。仓库样例为 https://api.deepseek.com/v1 和 deepseek-chat，核对模型权限及输出限制 |
| AI_SERVICE_CHECKPOINT_POSTGRES_URL | postgresql://yu_ai_checkpoint:替换为实际密码@localhost:5432/yu_ai_checkpoint，密码特殊字符需 URL 编码 |
| AI_SERVICE_CHECKPOINT_ENABLED、AI_SERVICE_CHECKPOINT_AUTO_SETUP | 均为 true。样例 REQUIRED=false，需单独核实数据库 |
| 前端 | src/request.ts 直连 http://localhost:8123/api，vite.config.ts 同时代理 /api。改端口要同时核对 |

默认工具预算 80、正式修复最多 3 次、生成输出 40960、协议预留 4096。AI_SERVICE_MODEL_CONTEXT_WINDOW_TOKENS 默认 65536，旧机部分实验用 98304。复测记录实际设置，不盲目扩大。

头像、封面和文档上传按需配置 OSS，图片搜索需要 Pexels。客服 RAG 默认关闭，启用时按 ai-service/README.md 配置 Milvus、嵌入、重排与发布依赖。ChromeDriver 可通过 app.screenshot.driver-path 指定。容器访问宿主机时按需改用 host.docker.internal。

## 5　日常启动与检查

终端一启动 Spring。保持后端根目录为工作目录，生成工程会放在此处的 tmp 下。

~~~powershell
Set-Location D:\VibeForge\yu-ai-code-mother-pythonAIOnly-version
mvn spring-boot:run
~~~

终端二启动 Python。首次及锁文件变化时执行 sync。Windows 使用项目 server 入口。

~~~powershell
Set-Location D:\VibeForge\yu-ai-code-mother-pythonAIOnly-version\ai-service
uv sync --frozen --python 3.12
uv run --frozen python -m ai_service.server
~~~

终端三启动 Vue。首次或锁文件更新时安装依赖。

~~~powershell
Set-Location D:\VibeForge\yu-ai-code-mother-frontend
npm.cmd ci
npm.cmd run dev -- --port 5173 --strictPort
~~~

终端四检查服务。

~~~powershell
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
Test-NetConnection localhost -Port 8123 -InformationLevel Quiet
(Invoke-WebRequest http://localhost:5173).StatusCode
~~~

访问 http://localhost:5173，使用测试账号登录。新库若需邮箱注册先配 SMTP。生成一个无需图片的 Vue 库存页，实际操作筛选、重置、二次修改和刷新，核对聊天记录。就绪接口不验证模型凭据，端口连通也不能代替功能验收。结束时各终端 Ctrl+C，按需停止自建容器，保留数据卷。

## 6　便携长链路实验

只用于隔离的本地开发环境。脚本通过真实模型、Spring 网关及实际构建运行 Python 主图，使用内存 checkpoint。移除了旧书店工程 ID 依赖并精简样式，不覆盖外层登录、SSE、生产任务台账或 PostgreSQL 恢复。原版 tmp/editfmt/ship.py 另需原书店及 seed.json。

先在独立目录安装浏览器，避免修改前端依赖。

~~~powershell
Set-Location D:\VibeForge\yu-ai-code-mother-pythonAIOnly-version\tmp\phaseA
npm.cmd install --no-save --package-lock=false playwright
.\node_modules\.bin\playwright.cmd install chromium
~~~

以下命令会产生真实模型费用并由 Spring 写入测试工程。确认预算 80。每次一个新标签，最后一个参数为分店数。先跑 26，再将两条命令的数量都改为 36。

~~~powershell
Set-Location D:\VibeForge\yu-ai-code-mother-pythonAIOnly-version\ai-service
$env:PYTHONPATH = '../scripts;tests;src'
$tag = 'baseline-' + [guid]::NewGuid().ToString('N')
.\.venv\Scripts\python.exe -X utf8 ..\tmp\phaseA\long.py $tag --unlimited 26
~~~

记下 start 后的完整数字 ID。检查 finish、matched、wrong、usage 及 tmp/phaseA/run-标签/ledger.json。对同一 ID 运行浏览器检查。

~~~powershell
Set-Location D:\VibeForge\yu-ai-code-mother-pythonAIOnly-version
$appId = Read-Host '输入 start 行的工程 ID'
node tmp/phaseA/long.cjs 26 $appId
~~~

26 家对照预期 completed、matched 26、无 wrong、total 26、left 0，浏览器退出码为 0。浏览器使用本地 dist，检查原库存、筛选和恢复。失败保留记录，不能拿其他 ID 或旧 dist 替代。脚本不清理工程。实验包不在 Git 中，换机请保留原 ZIP。

## 7　验证与排错

- 后端根目录执行 python scripts/quality/check.py。前端执行 node --test --experimental-strip-types tests/customerService.test.ts、npm.cmd run type-check、npm.cmd run build-only。
- 内部 401/403 核对三个令牌、profile 和进程环境变量。模型 503 检查凭据、网络和审核失败原因，保留审核。
- checkpoint 超时检查端口、角色、建表权限和 URL 编码。缺 JavaMailSender 检查 local 配置及 mail.host。
- Vue 构建失败检查 Spring 终端中的 Node、npm、依赖源、目录权限和工作目录。缺 vue-tsc 时先在前端按锁文件安装。
- 原账号存在但旧工程打不开，核对 MySQL、生成目录和部署目录是否来自同一备份。

手册按源码和样例整理。尚未在目标新电脑安装或验证真实端到端流程。
