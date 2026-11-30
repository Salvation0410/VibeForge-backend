# Vue 局部滚动优化执行计划

> 使用 subagent-driven-development 分工实施并复核；不提交继承的脏工作树。

**目标：** 隔离并减少新Vue项目局部滚动中的根溢出及共享面板样式遗漏，真实业务验收不手工修改产物。

**架构：** 复用Vue共享生成/修复/审查提示；独立CDP浏览器验收设施，不接入生产构建门禁或变更工具契约。

## 步骤

- [x] 阅读交接及源码，单变量DOM实验：688→375→688，排除单独min-width与外层section定位假设。证据tmp/vue-build-workset-20261124/round25-overflow-baseline.json。
- [x] 添加scripts/lib/vue-layout-probe.mjs几何探针和scripts/tests/vue-layout-probe.test.mjs真实浏览器夹具；先复现逃逸，验证局部包含块、合法滚动和未知情况不强判。使用已有Edge与Node，不安装依赖。
- [x] 新增Vue有限布局/共享样式指导与ai-service/tests/test_vue_layout_evidence.py最终适配器消息红绿回归，覆盖生成、普通/托管修复、单/多审查和静态隔离。
- [x] 运行Node探针测试及Python提示/上下文/修复回归；独立审查修正证据边界，不松预算与旧断言。Node159/专项369通过；最终全量5失败明确保留，非全绿交付。
- [x] 新建round25独立unlimited账本，重启Python加载新指导；真实业务修复样本22并新生成两个应用。每次业务请求保存SSE/任务、构建及Spring快照；不打印密钥。58次真实调用，不追加强制PASS。
- [x] 浏览器320/390/768/1440测根宽与局部滚动，检查过滤/查询/详情、辅助文字和数据保留；六张截图实际查看，记录26件数不一致及Reviewer偏好拒绝，不用hidden掩盖。
- [x] 更新AGENTS/ai-service README及docs/vue-scroll-containment-handoff-20261127.md；执行本轮验证，恢复正常上游并停止验收代理，保留Docker卷与私有配置。三份源码收尾hash不变，旧账本hash不变。
