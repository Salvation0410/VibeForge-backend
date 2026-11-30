# Vue重复ID与控件所有权优化交接（2026-11-27）

## 交付结论

承接 `docs/vue-initial-generation-handoff-20261127.md`，本轮实施支持范围内的重复ID漏检修复，以及父子筛选功能所有权指导。用户明确授权本轮真实模型调用不限总次数；独立unlimited审计账本最终 **76次**，没有提高生产60工具/三次正式修复预算。

**已真实验证新硬检查触发、正式修复、重新构建及Reviewer PASS闭环；不能宣称所有新页面质量通过。** 三份新应用及一次旧失败应用业务修复均唯一done、任务SUCCEEDED；其中新样本22窄屏根宽仍688px，页面验收未通过。没有手工修改生成源码、隐藏元素或篡改Reviewer结果。

保留继承的多轮脏工作树，未提交、推送、部署、合并，未改独立前端仓库。设计和执行计划位于 `docs/superpowers/specs/2026-11-27-vue-duplicate-controls-design.md`、`docs/superpowers/plans/2026-11-27-vue-duplicate-controls.md`。

## 一、原因与平台修复

### 1. 硬检查真实漏检原因

旧样本20中，App和OrderTable都有orders-title/order-search，且各自维护keyword/activeStatus、二次过滤列表。旧重复ID遍历把带 `@view` 的组件调用、带 `v-model` 的输入节点整体跳过，因而不能把两处ID组成同屏证据。

本轮对历史只读快照构造独立入口诊断：**staticBootstrap=true，旧issues=[]**。锚点摘要DYNAMIC_PAGE不是入口必然动态；不能把锚点跳过原因等同重复ID跳过原因。新脚本对同一快照给出两条准确路径证据：App.vue与components/OrderTable.vue的orders-title、order-search，checkedNodes=48、skippedSubtrees=9。诊断文件为忽略目录 `tmp/vue-build-workset-20261124/round21-old-snapshot-diagnostic.json`。

改动 `src/main/resources/vue/component-contract-check.cjs`：

- 放行静态参数事件监听；允许原生input/select/textarea无参数v-model参与字面ID证据收集，不执行表达式或组件。
- 条件、循环、动态/展开事件、组件v-model、动态ID/内容覆盖、插槽、未知组件及插槽调用仍保守跳过，不用相邻动态子树否定独立静态兄弟节点的证据。
- 内部--ids升级v2，包含issues、checkedNodes、skippedSubtrees、truncated和固定reason。计数仅代表有限扫描，不能由零问题推断全工程唯一ID。导出检查--exports仍v1。
- 保持原文件、节点、深度和问题上限；不新增浏览器生产门禁、模型调用、工具或错误码。

`VueComponentContractCheck.java`严格校验v2字段、计数、原因、截断一致性及根跳过时不得附证据；保留旧v1证据兼容，不为旧协议伪造覆盖计数。Builder将有限摘要与props/事件/锚点摘要组合，不覆盖前面的检查范围。Spring/Python网关契约版本及sourceIssues结构未改变。

VUE_DUPLICATE_ID沿原正式有限修复及安全工作集；VUE_SOURCE_CHECK_UNAVAILABLE仍直接失败，不让模型修运行环境。已有dist快路径未扩大检查，失败仍不回滚源码/dist。

### 2. 审查发现的误报边界已补回归

独立代码审查在新增事件路径复现三类风险，本轮未忽略：

1. `:text-content.camel`/`:inner-html.camel`成为DOM覆盖属性，不能把被覆盖的子标题算作同屏。现在归一化覆盖属性再保守跳过。
2. FooBar/fooBar对应连字符名有多个导入候选时，不能按导入顺序猜实际组件；内建Transition等也不能进入同名导入文件。现在歧义候选及内建组件跳过。
3. slot/结构template的tagType跳过必须计入skippedSubtrees，不能返回0/0伪装没有跳过。

新增边界测试先10失败，再全部通过；不为提高覆盖放宽这些边界。最终Node共148项通过。审查只覆盖本轮增量，不能称历史完整检查器已无误报。

### 3. 控件所有权指导，不新增语义硬门禁

`prompts/generation.py`共享VUE_CONTROL_OWNERSHIP，`prompts/review.py`将其传给Vue单/多Reviewer，现有修复路径复用生成指导。要求沿可见父子源码核对同一列表搜索、过滤、计数归属，允许一处持有或显式受控同步；允许独立列表和用户明确要求的多入口，不能仅因同名标题/变量/控件判错。

沿当前调用与初始化值核对，不假设未要求的子组件独立挂载或缺参场景来拒绝已受控实现；原文和结构化单属性范围优先。没有新问题码、新规则版本或强制合并功能。实际模型消息测试覆盖生成、普通/托管修复、单/多审查与静态分支不扩张。

## 二、真实模型验收与费用边界

账本 `tmp/vue-build-workset-20261124/round21-unlimited-20261127-ledger.json`，max_calls=null，0→76；发送前持久化预占，失败/取消仍计数。原41/60有限账本和此前594账本未修改。拆分为：独立Reviewer对照18次，三份应用创建6次，生成/业务修复SSE共52次（13+14+11+14）。没有健康探测模型调用。

真实应用由正常业务创建/SSE生成，文件和构建通过Spring网关；PG仅只读诊断摘要。成功SSE本身仍不携带requestId，运行器为latest-task-query-unverified，以下ID经任务/PG/服务日志关联，不声称来自SSE帧。

| 场景 | appId / requestId | SSE秒 / 供应商调用 | 工具 / 正式修复 | 实际链路 |
|---|---|---|---|---|
| 新样本21 | 483749420897759232 / 589f6b96-862d-4b17-9eda-3c1174f174b0 | 60.250 / 13 | 15 / 1 | 首轮必填props失败，修复后构建、Reviewer PASS |
| 新样本22 | 483749994074566656 / 35f4e4bc-c0cb-4b77-bb8a-60be7eaadde7 | 63.125 / 14 | 16 / 1 | 首轮构建PASS，真实Reviewer FUNCTIONAL_ERROR，3读1写后PASS |
| 旧样本20的业务修复（轮23） | 483743990788149248 / 5b8e7980-902e-4c4b-b62d-66992db8f5e7 | 32.937 / 11 | 9 / 1 | 普通修改6工具后VUE_DUPLICATE_ID，正式修复2读1写后构建及Reviewer PASS |
| 新独立列表样本24 | 483751380669526016 / a4a6302a-8dc6-4209-a719-f81da666ffc6 | 47.782 / 14 | 14 / 0 | 9写5读，首轮构建及Reviewer PASS |

均done=1、error=0、invalidFrame=0。21运行的Python在“不要假设独立挂载”的最后补充之前启动；22/23/24已加载该最终指导，不能把21称为最终提示版本的独立证据。Node误报边界补丁在这些生成后落地；随后重启Spring并对四份应用重新强制构建，验证最终检查器，不冒称它们此前都由最终脚本生成。

### 旧失败样本不是手工修好的

先只调用Spring project_build对原样本20做本轮增量检查，得到VUE_DUPLICATE_ID及两条sourceIssues（`round21-old20-delta-project_build.json`），不重做旧轮完整验收。然后发起正常业务SSE修复请求，保留数据/趋势/详情/筛选，不直接写文件。模型普通修改后仍残留重复ID，新硬检查实际触发正式修复；PG verification_history记录round0 VUE_DUPLICATE_ID，round1构建PASS、Reviewer PASS。

最终App持有keyword/activeStatus，子组件使用props与update事件的受控值，不再独立二次过滤；只剩一个订单列表标题与一个搜索框。浏览器确认重复ID、失效ARIA引用均无，查询和筛选可用。这是平台闭环证据，不是把模型声明当成功。

### Reviewer真实对照，保留误报

三个开发对照各重复两次：旧失败真实快照、独立列表、受控双入口。共三组18调用，不是未见独立集，不计算通用准确率。

- 第一组旧失败2次REPAIR，独立列表2次PASS；受控双入口1次PASS、1次误报REPAIR。误报声称已闭合option未闭合，又假设子组件独立挂载缺初值。首组构建摘要是设定的对照输入，不能算真实构建验收。
- 第二组为两个手写合法对照补实际Vite构建（复用已有依赖，独立tmp目录，不属于发布应用），同源码6次判定符合预期。随后补当前调用/初始化边界指导，最终组再6次符合预期；旧失败仍2次REPAIR，独立列表/受控多入口各2次PASS。
- 不据后续通过抹去最初误报，不能声称提示词消除了模型幻觉。原始理由仅留忽略目录review-evaluation JSON，不进入公共日志。

## 三、浏览器与源码实际核对

四个场景的桌面和390px截图均实际查看；通过只指下列观察范围，不代表全部交互、数据状态或设备。

- **21**：14个SVG趋势点金额与mockData一致，06-01至06-14，合计695300；10订单。一个搜索框，订单号/客户查询、状态select、统计快捷入口与select同步、详情按钮/关闭/Escape/遮罩通过；首单688+300×2=1288。无重复ID/失效ARIA/NaN/控制台或未捕获错误。390视口根宽初始375，局部滚动后390/390；图表340/520滚到180、末日期可达；表格340/760滚到420。SVG没有柱状元素，脚本空数组every=true不能用作“柱图通过”证据。
- **22**：7趋势值8620/10240/9310/12880/15420/11960/13640，合计82070，06-12至06-18；10订单。一个搜索框、唯一标题及无重复ID/失效ARIA；查询、select、详情及按钮/Escape/遮罩关闭通过，无运行错误。**390px根scrollWidth=688（client初始375，滚动后390），窄屏页面失败**，全宽截图有明显右侧空白。全新390px导航也复现688，不能只归咎于弹窗测试。
- 22初版观测脚本误用.overlay，而产物是.modal-mask，造成遮罩误记false并留下弹窗。已按实际DOM修正并保存首版诊断；最终遮罩true、列表回到10行，但根宽688仍复现。脚本适配错误不当作应用缺陷，也不抹去真实溢出。
- **23修复后**：原12订单和7趋势值保留，06-14至06-20、合计78440；查询、父级状态按钮、详情/按钮/Escape/遮罩关闭通过。一个搜索框，父子受控状态，无重复ID/失效ARIA/NaN/运行错误。390根初始375，局部滚动后390/390，表格318/640可滚到322。
- **24独立列表**：当前与归档各5订单、两个搜索框。两组订单号/客户搜索、各自状态筛选、结果计数、详情打开关闭均通过，操作一组不影响另一组；同时保留第一组搜索并筛第二组仍独立，重置恢复5/5。首单当前299+79.5×2=458，归档320+300=620，详情与数据一致。无重复ID、失效ARIA/label目标、NaN或运行错误。390根初始375/375，局部滚动后390/390；两表330/640均滚310、末列详情按钮可达。合理多控件没有被平台强制合并。

样本22源码还出现共享类命名不一致：多处使用panel/panel-head，而全局仅定义card等；桌面也缺少部分区域卡片视觉。此为可核对的样式缺口，不将其未经隔离验证就写成688根宽的唯一原因。局部图表/表格确能滚动不等于根页面不溢出。本轮没有临时修该产物或扩大成通用视觉门禁。

## 四、最终回归与运行状态

- Node **148通过，0失败**；`tmp/vue-duplicate-node-final.log`，含新增38项重复ID边界。第一批6失败、审查新增边界10失败均已红绿闭合，未删除旧测试。
- Java定向 **54通过，0失败/错误/跳过**，包含真实Node编译器集成及Builder摘要组合；`tmp/vue-duplicate-java-final2.log`及对应surefire报告。命令启用VUE_COMPONENT_INTEGRATION=true，VUE_CHECK_COMPILER_ROOT指向现有独立前端依赖，无新安装；不是全部Java测试通过的声明。
- Python最终全量 **3391通过、30跳过、2失败**，455.92秒；`tmp/vue-duplicate-python-full.log`。两项既有失败为LangSmith failed终态计数3与期望2，以及18k窗口test_vue_projection_respects_small_window_and_repair_artifact的VUE_CONTEXT_BUDGET_EXCEEDED。未改旧断言或增预算掩盖；本轮未再出现前轮三项reranker全量瞬态失败，也不称其已修复。
- Python最终专项 **196通过**，1.77秒，`tmp/vue-duplicate-python-targeted-final.log`；compileall、uv lock --check及git diff --check通过，仅既有LF/CRLF警告。无依赖变更。README/AGENTS已同步当前行为。

最终误报边界补丁后Spring重启，四份应用强制构建均成功，快照分别12/12/12/9文件且不截断；源码与各自业务请求完成后快照逐路径内容对比，收尾摘要留忽略目录。构建成功依然不能反证22的真实窄屏失败。

`round24-final-source-comparison.json`确认四份sameSource=true；Java最终脚本覆盖摘要分别为28/8、26/5、39/8、27/13（checkedNodes/skippedSubtrees），均reason=NONE、truncated=false。这是有跳过的有限扫描，不是全页面唯一ID或全部语义通过。独立复核确认三类误报修正闭合，新增38项专项及原审查7个夹具通过，没有将此表述为全代码无问题。

验收代理与代理上游Python已停止，Python恢复正常模型上游。最终live/ready、Spring和四份预览及Docker健康状态见 `tmp/vue-build-workset-20261124/round24-final-health.json`。基础ready不代表客服知识发布/检索全健康；Spring仍可见既有knowledge alias deferred，未扩张修客服链路。未重置Docker、重建卷、覆盖.env或打印令牌。

## 五、下一轮建议与未测项

1. 优先对样本22的688根宽和共享类缺失建立浏览器几何/样式加载的可复现诊断，先隔离实际溢出来源，再有限改生成/审查规则与真实重生成；不要仅检查overflow字符串或一律根hidden。不能从本轮直接宣称已找到唯一几何原因。
2. Reviewer曾出现合法受控实现误报，继续用实际构建证据及合法多入口作对照；新增源码证据不能等同语义理解可靠，不能为了通过强制PASS或删除合理功能。
3. 首次可见读取交验及省略后补读效率仍按上轮边界，24有5读/1重复但未据此宣称新交验触发或降本成功。本轮不无条件扩展停止策略。

未测全部筛选组合、全部订单详情、所有设备、并发/取消、外部写入和部署封面。动态ID/组件模型/条件和循环仍可能跳过静态重复检查，需要浏览器真实核对。后续实施按用户指令，不后台自动无限调用真实模型。
