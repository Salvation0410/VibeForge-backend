# 给下一位 Agent 的交接文本｜AI 生成效果优化阶段 A

请直接继续执行，不必重新规划或重复申请已授权事项。工作语言为中文。

## 接手位置

- 后端 D:/VibeForge/yu-ai-code-mother-pythonAIOnly-version，前端独立仓库 D:/VibeForge/yu-ai-code-mother-frontend。
- 先读 AGENTS.md、docs/ai-quality-handoff.md、ai-service/README.md、docs/vue-dependency-replay-20261228.md，再按需查 docs/vue-postwrite-evidence-20261228.md 和 docs/vue-heading-localization-20261228.md。
- 后端本地交接分支 codex/vue-budget-handoff，继承 7fcc12c（实现 e79ca5c）。PR #3 的远端源分支 codex/ai-quality-foundation，目标 dev，7fcc12c 的 CI 已通过，未合并。先核对两仓 git status、日志和 PR 最新状态，从包含交接及未合并实现的最新基线新建独立 codex/ 主题分支。不要从缺少前置代码的 dev 直接开始。
- 保留后端未跟踪 docs/project-agent-review-20261216.md、pelican-bike.html。前端已有改动 src/utils/customerService.ts、src/views/admin/CustomerServiceKnowledgeView.vue、tests/customerService.test.ts 不要混入。
- 四阶段治理已完成。严格按 A 降低重复读取 → B 提高首次生成成功率 → C 实际页面功能验收推进。A 尚未验收，不以估计百分比或合成样本通过代替验收。

## 最新用户决定与权限

用户原话：“不必局限于当前代码的工具调用预算或者上下文的总token 可以调整阈值 前提是你在对照实验中确认了阈值变更后生成的效果更好”。随后用户确认按此方向执行。该指示覆盖旧交接中固定工具和上下文预算的限制。允许先在隔离实验中调整，真实对照有可重复的质量收益后方可改默认值。可接受有依据的成本增加。最多 3 次正式修复保持不变。

本项目优化、分析、对照和真实应用验收已明确授权不限次数调用已配置真实模型，允许 --unlimited 和独立不限账本，不需每批再询问。保留预占、失败和成本统计。已有 tmp/localize-a/ledger.json 上轮结束累计 1654 次，避免并发运行多个脚本写同一账本。原 tmp/quality-ab-20261228/ledger.json 已用满 60/60，禁止修改、删除或复用。不得输出凭据或提交私有配置。允许按需启动本地 Docker、数据库、Redis、Spring、Python 和前端，使用专用测试应用。不得手工修补生成产物冒充成功。

保留 Spring 文件和构建权限边界、原有质量门禁、公共协议和完整审计。排除 Vue 不可变版本、回滚、发布竞态、扩展断点恢复、大规模重写 LangGraph、增设 Agent、全项目严格类型化。已授权更新 PR #3、检查 CI，未经明确授权不得合并。

## 已有证据

上一轮共 422 次真实模型调用。预读压力组各 48 项，其中 24 项重复同一道依赖题。基线到新版精确完成 41→48，无写交验 7→0，写前省略补读 139→130，写后 6→11，总工具 313→330，Token 980144→1116291。双方都成功的 41 项排除预读后，工具 107→122，省略补读 35→40。不能宣称整体降本。独立公告栏无预读两组各 8/8，未触发新增提示。

已保留写前纠偏时区分文字引用和写入目标的提示。不要重复尝试把标题搬到消息末尾（仅 2/12 成功）或通用写后提醒。新版写后 11 次省略中 6 次是同批第二目标必要读取，另 5 次发生在目标完成后。对应 tmp/localize-a/dep2warm.jsonl 第 3 行、dnewwarm.jsonl、dnewwarmagenda.jsonl、dnewwarmfresh.jsonl 各第 6 行。先看最后一个案例。

## 下一轮直接执行

1. 先检查实际生效配置和提供商支持范围，只输出非敏感数值。代码默认模型窗口 65536 Token，生成输出 40960，协议预留 4096，历史 24 KiB（两层 JSON 转义后的字节上界）。两种单位不能直接互换。检查 ai-service/src/ai_service/config.py、models/vue_context.py、models/vue_dependency_projection.py、models/openai_compatible.py、orchestration/vue_budget.py 及托管补丁预算逻辑。vue_max_tool_calls 字段当前有 le=60 校验。检查跨模块导入的常量、递归上限、诊断和真实请求，防止只改到其中一处。
2. 先固定当前版本为对照。复用 tmp/localize-a/ 下 depcomp.py、deprev.py、depsum.py、build.mjs 和真实代理，先检查脚本。旧标签含 base 会加载 66eddc1，不能把它当成本轮基线。使用新标签防止覆盖，确认实际消息命中候选阈值。ai-service 目录下设置 $env:PYTHONPATH="../scripts;tests;src"，用 .venv/Scripts/python.exe ../tmp/localize-a/deprev.py 新标签fresh --unlimited 跑公告栏，无 warm 为无预读。若忽略目录缺失，按专项文档重建夹具。
3. 第一批只改变历史容量，先测 24/32/48 KiB，有价值再测 64/96。用相同模型、温度、并发和输入，多次交错跑。先比较双文件能否同时完整可见及实际输入上限，再视需要单独测试 98304/131072 Token 窗口和生成输出预留。核实供应商支持，禁止静默降额或换模型。完整结果放不下仍按预算失败，不能截断源码。
4. 再根据实际触顶情况分别比较共享工具 60/80/100/120、每批 2/3/4、后续修复预留 12/16/20。候选值无需全部穷举。先单变量，后联合验证。没有触顶的样本不能用来证明扩容收益。生成与修复共享预算，不按阶段重置。先补失败或边界测试，再改生产逻辑。
5. 覆盖点名与未点名、单改、双改、双向依赖、预读和无预读。增加未参与调参的独立非标题样本，如筛选逻辑、共享数据和真实体积组件。分开记录首次生成、已有修改、普通修复和托管修复，补足后两者真实 Spring 全链路。检查扩容后剩余的写后补读，保留必要依赖读取。
6. 同时报告精确完成率、构建通过率及分母、修复次数、错误或无效写入、无写交验、模型和工具调用、首次有效写前调用、可见重复读、省略补读、必要依赖、预算失败、耗时和 Token。分开写前与写后、全组与双方成功子集。主看实际需求完成和正确性，不能把提前停止、Reviewer PASS 或构建通过当成功能验收。没有稳定收益则保留原默认值，记录负面证据。

## 验证及交付

根目录运行 python scripts/quality/check.py。ai-service 下开启 AI_SERVICE_POSTGRES_INTEGRATION=true，PowerShell 执行 $files=(Get-ChildItem tests/test_vue*.py).FullName 后运行 uv run pytest -q @files tests/test_subgraphs.py tests/test_tool_contract.py -o addopts="" -rs。上轮为 147 Python、85 Node、29 Java，扩展 1219 通过，不能当成本轮结果。

每轮主动更新 docs/ai-quality-handoff.md，记录基线、代码、成功和失败证据、授权范围、成本、未测项、下一步与 Git/CI。行为变化同步 ai-service/README.md。审查暂存差异，运行 git diff --cached --check，按中文 Conventional Commits 分目的提交。确认远端可快进后推到 github 的 codex/ai-quality-foundation 更新 PR #3，检查最新提交 CI，不强推、不合并。完成 A 后再做 B 的首建及修复统计，C 优先以 Playwright 固化 R15。
