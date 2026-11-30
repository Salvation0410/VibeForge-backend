# Vue件数与明细一致性优化交接（2026-11-27）

## 1. 本轮范围及结论

按`docs/vue-scroll-containment-handoff-20261127.md`第六节继续，未重新实施上一轮布局优化。采用共享Vue数量语义指导，修正多Reviewer遗漏修改范围的投影，并用真实业务修复样本26、新生成样本29。

**业务样本26的列表4件/详情2件已修复，原数据模块未变；新样本29的被测数量及运费优惠口径通过浏览器核对。不能因此宣称平台已可靠识别数量错误：最终提示下Reviewer对旧缺陷仍2/2漏检，分页对照仍1/2误报。** 新样本虽成功，但耗费58/60工具、重复读取40次，仍有明显成本和下一次失败风险。

保留继承的脏工作树，不提交、不部署、不手工改生成工程、不改私有配置或同级前端。Spring仍是工程唯一所有者；源码、构建均经Spring网关，PG仅只读状态摘要。生产60工具/三次正式修复、SSE、网关契约及规则版本未变。

## 2. 原因与实现

本轮重新经Spring读取样本26，12文件完整、非截断，逐文件hash与上轮最终快照一致。浏览器四宽度逐单打开10份详情，均复现SO20240608006列表4件、明细qty=1+1=2，金额2360正确。实际调用链：`src/data/mockData.js`分别维护items与products，`OrderTable.vue`消费items，`OrderDetail.vue`消费products。构建可以通过，因为这是重复业务事实脱节，不是Vue语法或组件契约错误。

- `ai-service/src/ai_service/prompts/generation.py`新增`VUE_QUANTITY_CONSISTENCY`，接入已有`VUE_RENDERED_CONSISTENCY`；`prompts/review.py`复用同一常量，覆盖Vue首次生成、普通修改、普通/工作集修复、托管select/patch及单/三角色审查。
- 仅在同一订单、完整同过滤/分页/时间口径明细上核对件数，优先sum qty；种类按明确商品/规格业务定义，不机械按行数或固定SKU去重。`items`可能是数组，不能凭名称猜类型。运费/优惠/退款合法；正确现有常量、上游汇总不用强制重构，不为凑数改明细金额文案。原文及结构化单属性范围优先，缺失截断不猜。
- `orchestration/nodes/verification.py`多审查改用现有`vue_review_context`白名单。此前只在准备结果存在时传部分历史，且漏掉baseline/editIntent；现在保留基线、顶层意图、图片、准备及有界原始历史，排除旧工具源码及规划反馈。用户历史仍最多六条、每条1000 UTF-16单位、初始需求2000；**基线和图片值本身未新增逐字段大小裁剪**，总输入仍靠原模型预算拒绝超限。不得称任意baseline均有界可装入，也不删除生成/修复持久化工具历史。
- HTML/MULTI_FILE普通生成/修复/单审查消息不加入新Vue指导。没有新增生产浏览器节点、数据硬门禁、错误码或模型阶段。提示增加会占用原输入额度，不扩容或截断源码规避预算。

## 3. 真实调用：73次独立账本，保留失败

沿既有用户不限真实调用授权，新账本`tmp/vue-build-workset-20261124/round28-unlimited-20261127-ledger.json`，max_calls=null，73次，最后completed。旧五份账本起止hash均相同，证据`round28-prior-ledger-hashes.json`与`round28-prior-ledger-comparison.json`。未重用旧有限或无限账本。

### Reviewer开发对照（30次）

顺序执行，无业务请求并发，结果与原始理由保存在忽略目录：

| 版本 | 真实旧缺陷26 | 合法数量/种类/同SKU重复行 | 运费优惠240=250+10-20 | 金额退款 | 分页总量7、本页3 |
|---|---|---|---|---|---|
| 原布局版指导，2次 | PASS两次，全部漏检 | 未测 | 未测 | 未测 | 未测 |
| 初数量指导，14次 | REPAIR一次、PASS一次 | 六次均PASS | 两次REPAIR | 两次PASS | 两次REPAIR |
| 最终边界指导，14次 | PASS两次，全部漏检 | 六次均PASS | 两次PASS | 两次PASS | REPAIR一次、PASS一次 |

初版金额拒绝理由承认金额恰好正确，但因消费模板未计算、假设未来变化而阻断；分页拒绝把明确分页总数直接与局部明细比较。最终补充“优先派生不是强制重构”后金额对照不再误报，但旧缺陷检出没有稳定改善、分页仍误报。不继续调到全PASS，不计算泛化准确率。

这些为开发对照，不是未见独立集；数量/种类/金额/分页夹具仅在内存构造，没有发布、构建或浏览器验收，build标为notExecuted。退款例是金额退款，不扣购买件数。不能把这些PASS当成夹具可构建或所有业务口径正确。详情见`round28-review-before.json`、`round28-review-after.json`、`round28-review-final.json`及忽略目录运行脚本。

### 正常业务请求

| 场景 | appId / requestId | SSE耗时 | 模型/工具/正式修复 |
|---|---|---|---|
| 28修复26 | 483758186045181952 / f46eecac-363f-4a4a-98a5-0aaf98a341e3 | 38.407秒 | SSE区间7次模型；5工具（3读2写）、0正式修复 |
| 29新订单后台 | 483767849809678336 / 3bd75764-70c9-4d65-8e55-421c6c561c18 | 76.922秒 | SSE区间34次模型，创建阶段另2次；58工具（46读12写，重复读40）、0正式修复 |

两者均done=1、businessError=0、invalidFrame=0、任务SUCCEEDED，初次业务构建/Reviewer PASS；另经Spring强制构建通过。成功SSE不直接带requestId，运行器仍标记latest-task-query-unverified；另读PG终态节点、日志及任务核对，不称ID来自SSE。耗时不包含创建/后续浏览器。

28修复只变`OrderTable.vue`：新增countItems(order)从products.qty求和，模板不再渲染order.items。两次写不代表两个文件；其余11文件逐字未变，包括原数据items=4仍保留但不用于列表件数，详情qty/价格/金额未改。不是手改数据常量掩盖问题，也不是清洗所有冗余字段。业务提示明确给出错误，因此不能据成功反推Reviewer能自动发现。

29数据用items数组，列表与详情共用summarizeOrder；每行唯一SKU是本次用户明确口径，因此Set计种类合法。第二单qty=3+1+2=6、3种，商品小计461+运费12-优惠30=443；最后一单303+10-25=288。六单件数3/6/1/4/1/5，种类2/3/1/2/1/3，实付326/443/147/281/258/288，列表合计1743、20件。

58工具说明首次生成仍可能在24KiB投影后反复补读。日志可见依赖投影2至4文件、其余省略及shared_bytes接近上限；目前只有相关现象，**未证明40次重复读取全都源于省略或已有INITIAL_VISIBLE_READ_LIMIT存在bug**。不能本轮顺手提高工具/历史额度或声称已解决收敛。

## 4. 浏览器证据

独占Edge新导航，320/390/768/1440四宽度，两份应用根scrollWidth/clientWidth分别305/305、375/375、753/753、1425/1425，无根横向溢出，未用根hidden遮盖。15px差值为本次浏览器滚动条，不是假定移动设备宽度。运行异常/console error为零，有限扫描无重复ID、失效label/ARIA引用、可见NaN。

- 28：逐宽度逐单检查10订单，列表件数与详情qty合计、金额、小计全部匹配；订单号/客户搜索、一个状态筛选、结果数及恢复10单通过。首行详情在局部表格滚动后真实指针命中，打开/关闭通过；其余逐单用DOM点击，只证明对应状态和数据，不冒称40次无遮挡指针操作。没有重新验证Escape等上一轮已知非实现行为。
- 29：逐宽度检查6单完整明细，件数、唯一SKU种类、逐行小计、商品总小计、运费、优惠、实付及列表/详情一致。分别搜索订单号/客户，四个状态逐项筛选及汇总计数/件数/金额，空结果及恢复6单通过。首单详情真实指针命中，打开及关闭后无根溢出。全部6单的逐明细DOM检查不等于所有鼠标/触摸状态证明。
- 已实际查看两份应用390/1440全页及29详情390/1440，共六张截图，确认窄屏采用局部表格滚动而非删除列。详情截图为全页捕获，固定层在文档滚动位置拼接，不据其截图坐标推断真实视口位置；打开态几何另有探针。未测试所有触摸、焦点陷阱、读屏、部署、外部资源及历史全部独立列表。

证据：`round28-before-interaction.json`、`round28-final-interaction.json`、`round28-final-layout.json`、`round29-interaction.json`、`round29-final-layout.json`及对应png；`tmp/quantity-new-browser.log`。脚本沿实际模板适配，未修改工程CSS/源码或业务数据。

## 5. 回归与运行收尾

- Node真实Edge及原组件/锚点/事件/载荷/重复ID回归：**159通过、0失败、0跳过**，`tmp/quantity-node.log`。未改Java生产实现，不引用历史Java验收冒充本轮。
- Python最终专项：**526通过**，`tmp/quantity-python-targeted-final.log`，含数量、审查节点、布局、控件、规则、审查证据、上下文、托管与构建修复。新增数量最终147项（含十路径真实小输入预算拒绝）及审查节点10项；种类夹具实际渲染kindDefinition/kinds。Fake仅证明消息和边界，不证明真实判断。
- 红绿证据：初数量111失败/6通过后117通过；新增静态汇总/分页边界131失败/6通过后137通过；再补十路径实际预算得到147。节点投影红灯5失败/5通过，修复后10通过。日志分别`quantity-red.log`、`quantity-boundary-red.log`、`quantity-boundary-green.log`、`quantity-scope-red.log`、`quantity-scope-green.log`。原小窗口超限测试未提高窗口、未裁剪源码绕过，内存移除新数量指导仍失败见`quantity-baseline-budget.log`。
- 第一次全量：**3652通过、30跳过、4失败**，451.10秒，`tmp/quantity-python-full.log`。其中两项API精确白名单仍按旧多Reviewer丢弃历史/基线契约断言，已按新契约更新：明确保留原baseline/历史值，继续禁止旧工具及metadata，当前artifact仍只含新快照。针对这两项复跑**2通过**，`tmp/quantity-api-contract-final.log`，不是删除安全断言求绿。
- 最终全量：**3683通过、30跳过、3失败**，292.81秒，`tmp/quantity-python-full-final.log`。失败为`test_langsmith_tracing.py::test_graph_suppresses_callbacks_and_records_actual_terminal[failed-failed-2-0]`（计数3/期望2）、`test_openai_compatible.py::test_vue_projection_respects_small_window_and_repair_artifact`（VUE_CONTEXT_BUDGET_EXCEEDED），以及`test_reranker.py::test_gpu_owner_lock_rejects_same_key_then_releases`（第一个测试worker启动时报CUSTOMER_SERVICE_RERANKER_UNAVAILABLE，未到预期同key拒绝断言）。前两项上轮已存在，第三项属本次复现的客服worker启动失败；未更改reranker、不推断唯一环境原因、不声称全量通过。中途另一次重跑被中断，日志`quantity-python-full-interrupted.log`只作过程证据，不计完成结果。
- 最终全量后仅对上述reranker失败测试孤立复跑：**1通过**、20.92秒，`tmp/quantity-reranker-followup.log`。这次未复现不抹去全量失败，不等于已修复，更不是完整reranker回归通过。
- `compileall`、`uv lock --check`、`git diff --check`通过，差异检查仅继承LF/CRLF提示。独立审查未发现本轮阻断代码问题，并推动补充种类实际模板、真实预算及API契约断言；不据代理结论替代真实验证。

最终恢复Python正常供应商上游，不修改.env；Spring沿用34352，Python正常服务监听11800，代理18002已停止，73账本最后completed。首次恢复进程23592在启动后消失且无终态日志，未确认原因；再次恢复11800经历客服依赖初始化后启动完成，不隐去这次短暂无服务。最终live/ready、两份预览均200，见`round28-final-health-recheck.json`；此前`round28-final-health.json`确实记录了UNAVAILABLE，不覆盖。Docker的Milvus及PostgreSQL健康、etcd运行，无需修复或重建卷。基础ready不是完整RAG健康证明。

收尾再次经Spring读取两份应用，各12文件非截断，与各自业务成功后逐文件hash相同，见`round28-final-source-comparison.json`。浏览器和Reviewer诊断没有改用户工程。旧五份账本hash再次核对未变。私有快照、令牌、会话、启动器均留忽略目录，未放宽.gitignore。

## 6. 下一轮优先事项

1. 优先定位29的46读/40重复读：保留真实工具历史，区分请求前真正可见重复与省略补读，再决定是否需要收敛优化；不得提高60工具或把提前交验当成功。利用本轮现有证据，不盲目重跑全部旧验收。
2. 数量Reviewer仍不稳定。若引入确定性数据证据或浏览器反馈，先独立设计有界能力、口径、取消及环境失败分类，不能用字段名/正则硬算所有业务；继续保留分页、种类、运费优惠退款及单属性范围反例。
3. 多Reviewer范围投影已有Fake节点及API回归，但本轮没有真实多角色业务验收或真实结构化颜色编辑；不能把默认单审查业务结果冒称多Reviewer/单属性真实效果。
4. 上轮Reviewer卡片样式误报未重做、未解决；客服reranker及知识发布警告不扩展处理。未做并发取消、外部写入、崩溃恢复或Vue回滚保证。

下一轮仍须用户新指令，不自动无限继续实验。
