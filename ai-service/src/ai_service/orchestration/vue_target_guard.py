"""明确字面替换的基线与交验。摘要只在父图及验证输入中传递。"""

import logging

from ai_service.orchestration.cancellation import GenerationCancelled
from ai_service.orchestration.vue_explicit_edit import capture_explicit_targets, resolve_explicit_edit
from ai_service.orchestration.vue_target_evaluation import (
    Target, completion_diagnostic, evaluate_targets, pending_edits,
)

logger = logging.getLogger(__name__)


async def _request(workflow, state, thread_id, arguments, phase):
    # 非模型核验不产生公开工具帧，避免暴露摘要、原文字面量和完整路径清单。
    workflow._raise_if_cancelled(thread_id)
    result = await workflow.tool_gateway.invoke(
        "vue_target_digests", arguments, app_id=state["app_id"], request_id=state["request_id"],
        tool_call_id=f"{state['request_id']}:target-digests:{phase}",
    )
    workflow._raise_if_cancelled(thread_id)
    return result


async def prepare_targets(workflow, state, thread_id, artifact):
    if (state["code_gen_type"] != "VUE_PROJECT" or state.get("edit_intent") is not None
            or not workflow.settings.vue_explicit_edit_enabled):
        return {}
    edit = resolve_explicit_edit(state["prompt"], artifact)
    if not edit:
        return {}

    async def invoke(name, arguments):
        return await _request(workflow, state, thread_id, arguments, "baseline")

    try:
        targets = await capture_explicit_targets(edit, invoke)
    except GenerationCancelled:
        raise
    except Exception:
        workflow._raise_if_cancelled(thread_id)
        raise ValueError("VUE_TARGET_UNVERIFIED: 无法确认修改前的目标文件") from None
    # 使用普通字典，避免图恢复时依赖自定义对象反序列化。
    return {"explicit_targets": [
        {"path": t.path, "baseline": t.baseline.hex(), "expected": t.expected.hex()} for t in targets
    ]}


async def verify_targets(workflow, state, thread_id, snapshot, update):
    """保留真实审查诊断，仅在通过后独立判定。每轮重新取证，不跨候选复用。"""
    if "explicit_targets" not in state or not update["quality_passed"]:
        return update

    async def batch(paths):
        return await _request(workflow, state, thread_id, {"codeGenType": "VUE_PROJECT", "paths": paths},
                              state.get("repair_count", 0))

    try:
        targets = tuple(Target(t["path"], bytes.fromhex(t["baseline"]), bytes.fromhex(t["expected"]))
                        for t in state["explicit_targets"])
        verdicts = await evaluate_targets(targets, snapshot, batch=batch)
        reason = completion_diagnostic(True, targets, verdicts)
    except GenerationCancelled:
        raise
    except Exception:
        workflow._raise_if_cancelled(thread_id)
        raise ValueError("VUE_TARGET_UNVERIFIED: 无法核验目标文件") from None
    logger.info("Vue target verification round=%d reason=%s count=%d unchanged=%d",
                state.get("repair_count", 0), reason, len(targets), list(verdicts.values()).count("unchanged"))
    if reason == "TARGET_COMPLETE":
        return update
    if reason == "TARGET_DIVERGED":
        raise ValueError("VUE_TARGET_DIVERGED: 目标文件出现预期替换以外的变化")
    if reason != "TARGET_INCOMPLETE":
        raise ValueError("VUE_TARGET_UNVERIFIED: 无法核验目标文件")
    pending = pending_edits(verdicts)[:6]
    return {**update, "quality_passed": False, "pending_targets": pending,
            "repair_feedback": "以下明确目标仍为原值，只补改这些目标并保留其他文件，完成后交验：" + ", ".join(pending)}
