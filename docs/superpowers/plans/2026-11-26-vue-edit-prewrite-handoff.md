# 已有Vue修改写前交验实施计划

**目标：** 在普通修改零成功写入的读取循环中尽早纠偏、交回可信验证，并保留原正式修复机会。

**架构：** 单独纯判断模块只返回warn/repeat/reserve动作，工具循环负责持久化私有状态、注入固定反馈及调用原finish；不改变repairWork或实际工具执行。

**技术栈：** Python、LangGraph、pytest，真实验收走Spring SSE及审计代理。

## 任务1：失败回放

- [x] 新增tests/test_vue_edit_prewrite_handoff.py，沿用ExistingEdit/ReadModel测试工具，将visible_file_fingerprints(project_vue_context(...))作为模型可见性取证。
- [x] 可见重复2文件：第6次读取后warning，继续4次重复后第10次读取交验；纠偏后成功写入走原写后路径。
- [x] 60工具场景将所有可见性标为未知，持续纯读应在48次交验；完整批次第二工具不得被丢弃。
- [x] 在旧实现执行专项，确认新增行为失败；原正式修复的基线测试保持。

## 任务2：实现

- [x] 新建orchestration/vue_edit_prewrite.py，提供existing_edit_prewrite_action(state, loop, enabled, max_tools, max_repairs)。返回None、warn、repeat、reserve之一。先核对正式已有普通修改、无成功写入、有效repair_count及剩余机会、完整批次及图片/待写文件，再按remaining<=12、连续4次及警告后新增4次判断。
- [x] vue_tool_loop.py新增两个TypedDict/initial_progress私有字段。model_turn仅未成功写入且私有警告存在时注入固定modifyReadFeedback，不改持久化context。
- [x] continue_loop完整批次结束、正式修复旧纠偏之后调用纯判断。warn只保存警告及可见重复总量并继续；repeat/reserve清理批次并finish。所有动作使用原固定计数日志。
- [x] 调整旧普通修改耗尽测试：有后续机会改为剩余12交验，无后续机会仍按旧上限失败。

## 任务3：边界与主图验证

- [x] 参数化资格：基线False/None/1/字符串、legacy、repair、缺轮次、最大修复数0、已成功写入、图片/pendingFiles、不完整/混合/未执行完批次。
- [x] checkpoint在警告后重建图恢复，计数和单次警告保留；缺私有新字段保守恢复。取消先于交验。
- [x] 父图回放先读取交验、构建失败、正式修复写入、重新构建及Reviewer通过；检查唯一终态和共享计数。
- [x] 执行uv run pytest tests/test_vue_edit_prewrite_handoff.py tests/test_vue_existing_edit_yield.py tests/test_vue_prewrite_guard.py tests/test_vue_repair_workset.py。
- [x] 执行uv run pytest、uv run python -m compileall -q src、uv lock --check及git diff --check；如全量仍有基线失败，单独记录并用同版本基线对照，不将失败改为通过。

## 任务4：文档、真实验收与交付

- [x] 更新ai-service/README.md和AGENTS.md当前行为，保留历史验收失败。
- [x] 启动原无限额代理、Python指向代理，确认Docker/Spring/PG健康；真实请求读取原159账本并记录增量。
- [x] 正常SSE修复上轮测试应用，观察新增原因与后续构建/Reviewer；再新建自然电商Vue生成。每个失败和未覆盖项写入doc/vue-build-repair-workset-acceptance-20261124.md。
- [x] 成功产物经Spring快照/构建核对，再浏览器检查功能；失败不得手改源码冒充通过。恢复Python正常上游，停止自建代理，确认服务健康及工作树范围。
- [x] 只提交任务代码、测试、设计及文档，中文Conventional Commit；最终报告实际改动、触发条件、证据、限制及下一轮建议。
