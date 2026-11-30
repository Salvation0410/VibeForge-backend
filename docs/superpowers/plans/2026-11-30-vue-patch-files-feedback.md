# Vue 托管补丁 PATCH_FILES 纠偏计划（2026-11-30）

目标：三个及以上写目标被拒绝后，让模型在当前 patch 阶段重做完整响应，明确只读依赖不计入写目标。保留两个已读写目标上限、两次纠偏、24 KiB 历史及其余预算。拒绝整批，不自动删第三个文件。

1. 在 `ai-service/tests/test_vue_managed_patch.py` 用真实适配器和确定性供应商响应覆盖四读三写被拒、纠偏后两写成功，以及持续违规终止。先确认旧提示回归失败。
2. 在 `ai-service/src/ai_service/orchestration/vue_managed_patch.py` 仅为 patch 阶段的 `PATCH_FILES` 给专用固定反馈，保持其他错误、工具执行及公开协议。
3. 运行 Python 回归，同步服务 README 和诊断交接，明确受控验证与真实收敛的证据边界。保留当前工作树的继承变更，不提交。
