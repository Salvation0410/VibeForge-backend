# Vue局部滚动与共享样式优化交接（2026-11-27）

## 结论与边界

承接`docs/vue-duplicate-controls-handoff-20261127.md`的第一优先项。本轮已隔离样本22的688px根溢出原因，经真实模型正常业务修复，320/390/768/1440四个宽度实测无根溢出；另新生成两份应用，同样完成有限浏览器验收。未手改应用源码、放宽60工具/三次正式修复、修改独立前端或私有配置、提交/推送/部署。

**不代表新应用全部质量通过。** 新样本26有一单列表件数4、商品明细数量合计2；Reviewer仍可能只凭缺卡片样式拒绝旧样本，没有证明它能自动识别这次几何故障。缺陷和真实拒绝理由保留，下一轮不能把它们写成已修复。

设计/计划：`docs/superpowers/specs/2026-11-27-vue-scroll-containment-design.md`、`docs/superpowers/plans/2026-11-27-vue-scroll-containment.md`。保留继承脏工作树，不能把所有git diff归为本轮新增。

## 一、原因隔离，不用猜测代替证据

通过Spring只读快照确认样本22仍与上轮最终源码逐文件相同、非截断，再以独占Edge新导航复现390px下root=688、client=375、body=375。

实际溢出来自订单表格末列表头的`.sr-only`绝对定位辅助文字，x=686.59、right=687.59。`.table-scroll`虽有overflow-x:auto，但容器及相关中间祖先均未建立局部定位包含块。诊断仅在DOM内单变量修改、每次还原：

| 临时诊断 | 根scrollWidth/clientWidth |
|---|---|
| 原样 | 688/375 |
| 仅订单section min-width:0 | 688/375 |
| 仅table-scroll position:relative | 375/375 |
| 仅外层section position:relative | 688/375 |
| 改辅助文字为fixed或static（仅隔离变量，不作为推荐修法） | 375/375 |
| 全部还原 | 688/375 |

证据`tmp/vue-build-workset-20261124/round25-overflow-baseline.json`。不能把宽表格内部TR/TD超出视口一律算根溢出，合法局部滚动本就允许其矩形超宽。

已加载CSS共103条规则，无panel类定义。共享面板样式缺失确实存在，但单改标题flex不消除688，不能将其当作唯一几何原因。本轮没有靠根hidden或删除辅助文字规避。

## 二、平台变更

- `ai-service/src/ai_service/prompts/generation.py`新增`VUE_LAYOUT_CONTAINMENT`，`prompts/review.py`复用；覆盖首次生成、普通修改、普通/托管修复、单/多Reviewer。
- 指导沿实际可见CSS、包含块与局部裁切链核对绝对定位内容，允许relative、适用transform等合法方式；不一律强制relative、不仅凭absolute判错。共享样式需实际生效，但panel等可以只是语义钩子，元素/属性选择器同样合法；纯卡片背景、内边距或class缺定义而无当前目标实质影响，不得单独阻断。
- 原文和结构化单属性范围优先；快照缺失/截断不臆断，源码风险不等于实测。没有新增生产检查节点、错误码、工具或自动浏览器反馈，现有responsive-containment@1和选择器版本4未改，旧准备结果不追补。
- `ai-service/tests/test_vue_layout_evidence.py`136项Fake最终消息回归。只证明指导送达和上下文保留，不证明模型语义判定。
- 新增`scripts/lib/headless-page.mjs`、`scripts/lib/vue-layout-probe.mjs`及`scripts/tests/vue-layout-probe.test.mjs`，独立浏览器随机端口/临时配置，按frame/loader等待新文档并允许重定向。观测根宽、局部滚动、定位及裁切线索并还原，不修改CSS或源码。只有显式设置VUE_LAYOUT_BROWSER才执行真实浏览器夹具。

`.gitignore`只对白名单内这三份可复用脚本放行，其余本地脚本与tmp继续忽略，未把会话、源码快照或私有验收文件暴露为待提交文件。

独立审查复现了初版URL严格相等误判重定向、RTL正向滚动误判两个问题，均已补真实回归修正。清理先尝试关闭独占浏览器并等待退出，失败不替换原始异常；不保证任意OS故障强制清理。局部末控件水平可见不证明祖先无遮挡/可点击，真实业务另用指针命中检查；AX列名仅证明夹具语义，不是完整读屏测试。

## 三、真实调用账本及业务证据

沿用户“不限制真实模型调用”的授权，新独立`tmp/vue-build-workset-20261124/round25-unlimited-20261127-ledger.json`，最终**58次**、max_calls=null。没有继续使用或修改旧76、41/60及594账本；起止哈希另存。失败/取消仍由代理预占计数，生产工具预算不变。

含一次已有应用业务修复、两份新应用创建及生成、10次独立Reviewer开发对照。部分对照与样本27并发，运行器usedDelta为共享代理区间值，不能直接当成该请求独占调用次数；总量以独立账本为准。以下秒数/工具数不混作供应商调用数。

| 场景 | appId / requestId | SSE耗时 | 工具/正式修复 | 真实链路 |
|---|---|---|---|---|
| 25修复旧22 | 483749994074566656 / b504d730-bc85-4063-968a-4d6f4d99ca07 | 19.656秒 | 16 / 0 | 13读3写；构建与Reviewer首轮PASS |
| 26新普通后台 | 483758186045181952 / a00c8d67-e035-4ee0-a410-6644f0165b62 | 78.187秒 | 31 / 2 | 初轮required props失败，正式修复后重复ID失败，再正式修复后构建/Reviewer PASS |
| 27新独立列表及长内容 | 483758532410806272 / 6329489b-5b10-435e-b156-cdb9094dea4c | 40.843秒 | 11 / 0 | 10写1读；构建和Reviewer首轮PASS |

三个业务请求均done=1、businessError=0、invalidFrame=0、task SUCCEEDED。成功SSE仍不直接携带requestId，运行器标注latest-task-query-unverified；另读PG状态关联节点/工具/验证记录，不冒称ID来自SSE。项目构建和源码快照全部通过Spring网关，PG只读诊断，不直改MySQL。

旧22业务修改后，源码实质变化只有OrderTable.vue及styles.css：局部table-scroll增加relative/max-width，表头建立定位上下文，全局补齐panel系列样式。3次写入不等于3个不同文件。数据模块逐字不变，其他10份文件也未变。

### Reviewer对照：不能只看verdict

初组4次：旧22两次REPAIR、修复后两次PASS，但旧样本拒绝只引用卡片类缺失，**没有识别已知的定位逃逸**，存在把装饰性缺失升级阻断的风险。补明确语义钩子/等效选择器边界后最终6次：旧22仍两次REPAIR、修复后与合法语义钩子夹具各两次PASS。旧样本理由仍偏向卡片外观，不能宣称纠偏解决了Reviewer误报或能够自动捕获根溢出。

语义钩子夹具从27快照复制到独立tmp目录，只在测试副本中把容器class改为panel/panel-head、等效CSS改为section/header元素选择器；真实Vite构建及四宽度浏览器通过，12行保留。未发布、未改用户工程，复用已有依赖，没有安装新依赖。这是开发对照，不是未见独立集，不计算通用准确率。

版本区别：25/26/27生成及业务Reviewer使用本轮首版布局指导；最后“语义钩子/不因缺卡片外观拒绝”补充在这些请求之后。最后6次独立Reviewer加载最终指导，收尾Python也加载最终代码，不能把三份业务生成伪称最终补充后的独立生成证据。

## 四、浏览器验收与剩余缺陷

三份应用均在320/390/768/1440新导航，根scrollWidth/clientWidth分别**305/305、375/375、753/753、1425/1425**，15px差值来自本次桌面无头浏览器垂直滚动条，不是窄屏失败。根/body overflowX均visible，没有根hidden掩盖。有限局部扫描未截断，无重复ID/失效label或ARIA引用/可见NaN/运行异常及console error。六张390/1440全页截图实际查看，不能据此声称全部设备通过。

- **25旧22修复后**：7趋势值与原数据一致，06-12至06-18、合计82070；10订单，首单688+300×2=1288。原搜索、状态筛选、结果数、详情按钮/关闭/Escape/遮罩通过。四宽度表格可滚到末列详情，辅助“操作”列名在AX树保留；390表格与趋势可见宽313，局部内容760/520，滚动末端仍无根溢出。数据未变，未重做此前全部状态组合。
- **26普通后台**：7趋势值142000/168500/155200/189300/176800/214600/240000，06-03至06-09、合计1286400。7根柱实际非空且高度为正，不再用空数组every当证据。10订单，四宽度订单号/客户查询、状态筛选、结果计数通过；局部滚动后首行详情按钮真实指针命中，弹窗打开/关闭、打开状态几何也无根溢出。按钮及遮罩关闭通过，Escape没有实现，原始需求未明确要求Escape，不伪称通过。
- **26仍有数据缺陷**：四宽度逐单打开10个详情，金额和小计匹配，但SO20240608006列表items=4，两个商品qty分别1、1，实际合计2；金额2360一致。这是生成数据重复存储不一致，不是溢出问题，未修改数据掩盖，也未把Reviewer PASS当全质量通过。
- **27独立列表**：当前/归档各6单；长英文订单号和长客户名保留。四宽度两组分别查询、状态筛选、结果计数通过，混合操作独立，重置6/6；两组详情按钮均真实指针命中，可同时打开并分别关闭，打开状态无根溢出，商品表也局部滚动。首单当前399+39×2=477，归档899，详情正确；并非每一单/每个组合都测过。

观测适配错误已纠正并保留首版：26初次套用22脚本时遮罩选择器和图表类不匹配，按实际overlay/chart-*修正；Escape仍真实不支持。27首版计数正则在嵌套模板字符串内转义丢失，改为[0-9]后与真实行数一致。脚本错误不归为应用缺陷，不据修正抹去26件数不一致。

证据均在忽略目录`tmp/vue-build-workset-20261124/round25-*`、`round26-*`、`round27-*`；共享源码快照/原始Reviewer理由不进入公共日志。几何、交互、截图与SSE分别存放，不互相替代。

## 五、本轮回归及运行状态

- Node最终**159通过、0失败、0跳过**，`tmp/vue-scroll-node-final.log`；其中新浏览器夹具11项，含绝对定位逃逸反例、relative/transform合法方式、辅助列名AX、LTR/RTL、非零滚动还原、裁切/截断提示及导航302/同URL新文档。使用真实Edge，不是跳过的集成验证。
- Python最终专项**369通过**，`tmp/vue-scroll-python-targeted-final.log`；包括布局/控件指导、既有responsive规则、审查证据、上下文与托管/构建修复。新增136项属于Fake投影回归，不替代58次真实调用。
- Python第一次本轮全量：**3527通过、30跳过、2失败**，312.08秒，`tmp/vue-scroll-python-full.log`。最后语义钩子补充后的最终全量：**3524通过、30跳过、5失败**，300.59秒，`tmp/vue-scroll-python-full-final.log`，不能用前一次结果掩盖最终失败。
- 两项既有失败仍是LangSmith failed终态计数3与期望2，以及18k窗口的`test_vue_projection_respects_small_window_and_repair_artifact`。新增指导移除后小窗口失败仍可复现；未改旧断言或提高预算掩盖。
- 最终全量还复现历史出现过的三项reranker子进程测试失败：`test_spawn_worker_normal_result_and_unavailable_protocol`、`test_spawn_worker_timeout_shutdown_terminates_permanent_child`、`test_large_blocked_ipc_send_does_not_block_loop_and_aborts_child`，均在worker启动阶段报CUSTOMER_SERVICE_RERANKER_UNAVAILABLE。本轮没有修改reranker，不能据先前某次通过称其已修复，也不未经隔离就断言唯一原因是资源竞争。
- 随后单独运行完整`tests/test_reranker.py`：**38通过**、109.48秒，`tmp/vue-scroll-reranker-followup.log`。这说明本次孤立运行未复现三项失败，不抹去最终全量5失败，也不作为reranker已修复的结论。
- `compileall`、`uv lock --check`、`git diff --check`通过，只有继承的LF/CRLF提示。独立复核确认本轮两项浏览器误判修正，未发现所审增量的新阻断问题，不代表历史全代码无问题。本轮未改Java生产代码，未重跑Java全量，不能把上轮54项当本轮新结果。

最终三份源码再经Spring读取，与各自业务后快照逐路径内容hash相同，12/12/9文件、均未截断，见`round25-final-source-comparison.json`。浏览器及Reviewer诊断没有写回应用。

另对25/26图表在四宽度实测末日期：分别06-18与06-09，局部滚动末端文字完整处于容器水平边界内、根宽仍等于client，见`round25-chart-end.json`；不是用“滚动条存在”替代内容末端可达性。

最终Python已重启为正常模型上游并加载最终提示补充，监听34660；Spring沿用34352，未改配置。Python live/ready、Spring及三份预览均200，Docker的milvus-standalone与langgraph-postgres健康、etcd运行。独立验收代理已停止，58账本completed；旧三份账本hash未变。证据`round25-final-health.json`。基础健康不代表完整客服知识链路通过，既有knowledge alias deferred未扩张处理。本轮无需Docker修复，未重建容器或卷。

## 六、下一步建议

1. 优先处理样本26的items=4而详情qty合计2：区分“商品种类数/件数”语义，尽量从唯一明细派生展示数量，沿生成/审查/有限修复共用；不要对业务允许的金额差异不分折扣运费硬判错。本轮未做通用数据一致性门禁。
2. Reviewer仍未给出根溢出的正确证据，只靠提示不足。若后续引入浏览器反馈，应单独设计有界、可取消、环境不可用失败分类及结构化几何证据，避免截图库/根hidden/纯样式偏好成为错误的硬门禁。本轮只有显式本地验收探针，没有生产自动浏览器验收。
3. 保留合法独立列表、语义钩子与等效选择器对照。最终指导还需新的业务生成证据，不据两次Reviewer PASS称泛化已证实。并行验收需要独立请求归因才能准确拆分模型调用，当前只有共享总账本。

未测真实移动设备/触摸、全部筛选组合、全部27订单、完整辅助技术、路由/外部资源/部署、并发外部写入/取消/崩溃。不自动无限继续实验，下一轮按用户指令实施。
