# Vue 件数一致性执行计划

> 使用executing-plans连续实施，独立子代理只读审查；保留当前codex/python-ai-only继承工作树，不提交。

**目标：** 减少同口径订单件数与完整明细不一致，保留合法数量/金额差异。

**架构：** generation.py共享指导由review.py复用；无生产节点、错误码或预算改动。

- [x] 读取交接及快照，确认items=4与qty=1+1及实际消费模板，核实服务监听。
- [x] ai-service/tests/test_vue_quantity_evidence.py最终147项，十条Vue路径及静态隔离、实际预算检查；种类模板实际消费，红绿日志保留。
- [x] generation.py新增VUE_QUANTITY_CONSISTENCY由review.py复用。另修复多Reviewer漏传基线/editIntent，复用现有白名单；节点10项及两项API契约更新通过，不混旧工具源码。
- [x] 新round28独立unlimited账本73次，旧五份hash不变；30次真实Reviewer开发对照、26业务修复及29新生成，不手修产物。最终Reviewer仍漏检且分页误报，保留失败。
- [x] 浏览器四宽度旧10/新6单数量及对应金额通过，六图实际查看；新58工具/40重复读未解决。专项526/Node159通过，最终全量3683过30跳过3失败，不称全绿。
- [x] README/AGENTS及新交接完成；恢复Python正常上游11800、Spring34352，两份预览及live/ready200，代理停止，源码收尾hash未变。短暂恢复失败如实保留。
