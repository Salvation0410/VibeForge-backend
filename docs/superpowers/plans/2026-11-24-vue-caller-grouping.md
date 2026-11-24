# Vue 调用方分组实施计划

> 本会话按 executing-plans 逐项执行，沿用现有专用分支；用户已授权继续优化及本轮不限次数真实调用。

**目标：** 减少可信同文件属性错误被拆成互相重复的工作集任务，同时支持不限次数且持续计数的本地真实验收。

**结构：** vue_build_repair.py仅组织可信证据；验收代理和SSE运行器仅调整本地测试额度表示；不修改Java契约或生产工具/修复上限。

- [x] 在 test_vue_build_repair.py 增加同文件合并/跨文件稳定顺序/600字符拆分测试，运行看到失败；实现稳定分组并运行原工作流回归。
- [x] 在 test_acceptance_model_proxy.py 和 test_structured_edit_acceptance.py 增加无限额计数恢复/模式拒绝/真实发送审计模拟，先红后绿；CLI加入互斥 --unlimited，账本null显式表示无上限，SSE允许null并保留严格类型校验。
- [x] 运行相关pytest、compileall、uv lock --check和diff检查；同步README及AGENTS当前边界。
- [x] 启动独立无限额审计账本和Python代理配置；通过模型建立隔离测试应用，正常SSE修复及普通续改，保存请求ID、账本计数、构建/Reviewer诊断；不手改生成源码。实际81次许可，6个SSE请求均失败，真实闭环未通过，见第四轮交接，不宣称修复完成。
- [x] 恢复Python正常上游并验证健康，追加真实验收交接，核对变更后提交中文Conventional Commit。live/ready及checkpoint正常，Spring/前端保留，验收代理停止；真实验收失败限制保留。
