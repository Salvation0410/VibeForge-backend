# Vue 托管补丁写前语法预检交接

日期：2026-11-26。仓库 `D:/VibeForge/yu-ai-code-mother-pythonAIOnly-version`，分支 `codex/python-ai-only`。承接 `docs/vue-new-project-reliability-handoff-20261126.md` 的首要下一步。保留既有未提交改动，未推送、合并或修改独立前端仓库。

## 结论

本轮已实现写前语法预检，上一轮 `OrderStatusStats.vue:57:3 Invalid end tag` 的原始坏源码经真实 Spring 网关被准确拒绝；没有修改该历史产物。新增两次真实模型生成均构建成功，但最终仍为 `QUALITY_REVIEW_FAILED`，新应用整体验收 **未通过**。不要把预检、构建通过、Fake Reviewer PASS 或浏览器某项通过称为生成成功。

## 本轮代码改动

- 新增内部非模型工具 `vue_patch_validate`，同步 Java 枚举、Spring 控制器和共享 JSON Schema。Spring 绕过幂等缓存，整批最多两个候选，每文件最多12000字符，沿现有沙箱验证路径，不向项目目录写候选。
- 新增 `VuePatchSyntaxCheck`，可信脚本在系统临时目录以 `--syntax` 模式解析整批候选。普通 Vue SFC、JS/MJS、TS、CSS 使用项目已有 Vue 解析器；不加载用户构建配置、不执行候选组件。普通 SFC 样式亦预检，未知语言、外部块、自定义块等返回不可用。宏语义、导入接口、样式效果及运行时数据类型不由此保证。
- 输出只允许版本、状态和最多四个 `{file,kind,line,column}`；种类为 SFC/SCRIPT/TEMPLATE/STYLE。拒绝自由文本编译错误、不可信路径、越界位置及不一致协议。进程15秒上限，沿现有 CommandRunner 处理线程中断和进程清理，临时文件 finally 尽力删除。HTTP 断连不等同于 Spring 线程一定被即时中断，不新增强制退出保证。
- Python 托管补丁在精确替换及工具参数校验后、排入第一个写工具前调用该网关。任一候选非法整批零写入，使用原有每阶段两次格式纠偏，固定 PATCH_SYNTAX 和位置仅供当前补丁模型。环境、传输或协议错误直接 `VUE_PATCH_CHECK_UNAVAILABLE`，不让模型修环境。
- 自动预检不计模型工具数，不改变60工具/三次正式修复。候选不进入公共事件、普通工具历史或父状态新增字段。写入后的多文件操作仍非事务，未实现 Vue 回滚，也不保证候选与写入之间没有并发变化。
- 更新 `ai-service/README.md`、`AGENTS.md` 和实施计划。增加整批拒绝、旧文件非法、两次纠偏耗尽、取消、协议/环境异常、checkpoint 和跨文件数据形状回归。

## 本轮真实验收

使用原中文电商运营后台需求，正常创建应用并走业务 SSE。原不限次数审计账本 `tmp/vue-build-workset-20261124/round4-unlimited-ledger.json` 从502增至544，未换账本、重置或修改上限。总增量42包括创建应用请求；两次 SSE 增量分别20和18。

| 样本 | 请求 | 结果 |
| --- | --- | --- |
| 483437590660874240 | 398ffb47-6734-42f7-9828-e4cf15e21701 | SSE 76.641秒、20次模型调用。24/60工具，3/3正式修复。构建依次经过 npm错误、必填属性、重复ID，末轮构建通过。Reviewer REPAIR，4个 FUNCTIONAL_ERROR；单一 business-error、0 done，台账FAILED。 |
| 483438815540256768 | 01c3ecaa-7375-4bdc-b558-0898578bd523 | SSE 91.219秒、18次模型调用。23/60工具，3/3正式修复。相同三类构建问题消耗修复轮次，末轮构建通过。Reviewer REPAIR，4个 FUNCTIONAL_ERROR；单一 business-error、0 done，台账FAILED。 |

两样本的托管补丁确实经过写前网关；本轮未观察到真实模型产生非法语法候选后再纠偏成功的实例，这条分支由回归覆盖。历史坏源码经真实网关返回 SFC 57:3、30:3，证明该具体故障可在写前拒绝，不证明模型一定收敛。两个新样本均重新通过网关强制构建及获取源码快照，均12文件、未截断；没有手改生成产物。

### 浏览器事实（Edge，桌面1440px及窄屏390px）

第一样本：10行订单；按订单号、客户搜索通过，实际按钮状态筛选通过。7个图表列但出现NaN，10个订单状态单元格文案为空；详情按钮没有打开对话框。存在 `orders-title` 重复及无唯一目标的ARIA引用，销售趋势/订单列表标题重复。根节点未观察到横向溢出，控制台无异常不能证明功能正常。

第二样本：10行订单；两种搜索及实际按钮筛选通过；无已渲染重复ID或错误ARIA目标。趋势组件报 `undefined.toLocaleString`，详情报 `undefined.reduce`，详情未打开；页面重复销售概览、订单状态和订单列表标题。窄屏根节点未观察到横向溢出。详情关闭路径未能测试，不能算通过。浏览器观察脚本已适配实际按钮而非仅寻找select，避免将选择器未命中误判为筛选失败。

## 新建 Vue 仍失败的原因及下一步方案

1. **共享数据与消费者分别生成，字段/类型契约未对齐。** 第一例趋势实际为 `amount`，组件读取 `sales`；订单有数值 `items`、商品数组 `products` 和 `createdAt`，消费者却用 `items`数组、`date`、`statusLabel`；概览的 `hint` 与组件的 `trend`也不一致。第二例趋势同样字段错用。已有“先写数据、读取实际字段”提示没有阻止真实失败，不能再把继续堆同类提示当修复完成。
2. **事件名称正确也可能载荷错误。** 第一例子组件发 `view`，父组件听 `view-detail`；第二例名称均为 `view`，但子组件发 `order.id`字符串，父组件直接当订单对象交给详情，因此出现items.reduce错误。单纯强制构建/事件名检查不能证明这条链路正确。
3. **零散构建修复消耗全部三次正式机会。** 缺失导出、required props、重复ID各消耗机会，首次真正功能审查到达时没有余量。工具尚有剩余不代表可以擅自扩充正式修复轮次。
4. **精确替换以前不保证候选语法。** 本轮已在托管补丁写前解决拒绝机制；它不会自动修复上述跨文件语义，也不覆盖普通生成/legacy写入。

建议下一轮先做窄范围的“生成依赖契约上下文”：让共享模块和子组件的实际导出/字段/props/emits/载荷作为后续消费者可见的有界证据，消费者丢失源码上下文时在现有预算内补读。验证最终模型消息确实包含当前证据，不仅检查提示词文字。父子标题/ID由一个明确拥有方负责；同一验证轮收集可确定的多个硬证据再组织有界修复，须先设计并验证与现有三次修复语义兼容，不能简单放宽门禁或增加预算。

不要引入新的全工程类型系统、模型工具、重型schema依赖、Java模型执行或无限自动修复来掩盖问题。固定回归保留 value/sales、amount/sales、status/statusKey、items数字/products数组、事件ID/对象这几类真实形状；浏览器继续验证趋势实际数值、日期范围、状态文案、两种搜索、筛选、详情打开/关闭及窄屏。新一轮需拿到正常入口的唯一done和真实Reviewer PASS后，才能声明新建生成成功。

## 回归证据

- Node最终110项全部通过：四个Vue检查器测试文件，日志 `tmp/vue-patch-preflight-node-all.log`。
- Maven最终109项，106通过、3跳过、0失败/错误。包括新增4项预检Java测试和控制器参数边界，日志 `tmp/vue-patch-preflight-maven-final.log`。跳过的真实解析器条件用例不计为通过；真实网关历史坏源码另有证据。
- Python最终专项150项全部通过：`test_vue_managed_patch.py`、`test_tool_contract.py`、`test_vue_build_repair.py`、`test_vue_review_evidence.py`，日志 `tmp/vue-patch-preflight-python-targeted.log`。
- 本轮曾跑全量：3073通过、30跳过、4失败，日志 `tmp/vue-patch-preflight-python-full.log`。其中交接已知的 tracing终态计数和18k上下文窗口各一项仍失败。另两项reranker子进程/GPU owner锁在该次全量失败，独立重跑两项均通过（36项未选），只能记为独立复跑通过，不能改写全量为全绿。全量之后又追加证据夹具和边界用例，最终变更由上述专项覆盖，未再次跑最终全量。
- `compileall -q src`及`uv lock --check`通过。没有新增依赖。

## 运维与证据位置

真实报告/脱敏状态/源码快照/浏览器结果：`tmp/vue-build-workset-20261124/round15-*`、`round16-*`；其中源码快照属于本机敏感业务证据，不要提交。真实调用账本、session及私有配置仍留忽略目录，不输出密钥。

验收后停止临时计数代理，Python恢复正常上游；Spring保持当前构建运行。最终健康检查另见 `tmp/vue-build-workset-20261124/round16-final-health.json`。未部署、推送或合并。本轮没有取得远端PR评论/审批，不重复宣称已完成线上PR审查。
