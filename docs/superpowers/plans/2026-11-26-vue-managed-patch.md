# Vue托管补丁修复实施计划

**目标：** 由工作流调度当前问题的选择、读取、补丁、写入与交验，降低模型协议职责。

**架构：** models/vue_patch.py负责严格协议及纯补丁转换；orchestration/vue_managed_patch.py负责可恢复节点，现有Vue子图路由托管节点；真实适配器提供可选repair_patch。原工具、父状态及SSE不变。

**技术栈：** Python、LangGraph、pytest、Spring工具网关及真实模型审计代理。当前codex分支干净，直接在当前工作区按用户授权实施，不创建并行任务。

- [x] 新增严格选择/补丁反例测试，旧实现先执行确认缺能力；选择清单安全去重、最多4读取；补丁最多12条/2文件、唯一old、真实变化，非法整批不写。
- [x] 新增vue_patch.py，独立提示与parser；ModelTurn增加私有repair_patch载荷；OpenAICompatibleModel.repair_patch使用原生成输出/输入预算与24KiB历史投影。投影按托管readFiles强制完整可见。
- [x] 新增托管节点：select/patch模型节点、验证、逐工具执行/游标推进。正式且能力/问题清单合格才启用；旧checkpoint缺私有状态沿原节点。成功写入才推进已尝试项，完成仍经图片及父图构建/审查。
- [x] 测试checkpoint第二读取/第二写入恢复、失败写入不推进、取消、实际预算不重置、格式共享两次纠偏、真实适配器消息隔离、父图重建和私有输出隔离。
- [x] 运行新专项、原Vue/模型/子图相关回归，compileall、uv lock --check和全量pytest；既有失败对照HEAD，不改无关断言掩盖。
- [x] 同步AGENTS/AI README及逐轮交接；保持60/3，复用298起无限额账本，正常SSE真实验收已有与新应用，记录请求/工具/修复/供应商计数与浏览器观测。
- [x] 停代理、恢复正常Python和服务健康，核对独立前端既有修改未动；git diff --check，中文Conventional Commit，仅提交任务文件并向用户说明限制和下一步。
