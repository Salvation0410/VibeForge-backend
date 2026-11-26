"""正式Vue修复的托管调度；模型不决定工具或完成推进。"""

import logging
from copy import deepcopy
from dataclasses import asdict

from ai_service.models.input_review import InputReviewError
from ai_service.models.tool_contract import validate_vue_tool_call
from ai_service.models.vue_patch import parse_patch_payload, patch_tools
from ai_service.orchestration.routing import _raise_for_incomplete_model_turn
from ai_service.orchestration.vue_budget import (
    is_complete_file_read, NEXT_REPAIR_TOOL_RESERVE, REPAIR_TOOL_RESERVE,
)

logger = logging.getLogger(__name__)


def initial_managed_patch(work):
    return {"issues": work["issues"], "manifest": work["manifest"], "issue_index": 0,
            "stage": "select", "read_files": [], "sources": {}}


def create_managed_patch_nodes(workflow, emitter, thread_id):
    async def model_turn(state):
        workflow._raise_if_cancelled(thread_id)
        loop = state["vue_loop"]
        managed = loop["managed_patch"]
        # 仅当前问题进入模型，不把旧协议反馈或其他问题当成待执行指令。
        context = {key: value for key, value in state["context"].items() if key in {
            "prompt", "initialPrompt", "conversation", "currentArtifact", "imageAssets", "imageUsagePolicy",
            "imageAssetsApplied", "editIntent", "generationPreparation", "codeGenType",
        }}
        context["repairPatch"] = {
            "stage": managed["stage"], "issue": deepcopy(managed["issues"][managed["issue_index"]]),
            "allowedFiles": list(managed["manifest"]), "readFiles": list(managed["read_files"]),
            "remainingToolCalls": workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0),
        }
        if managed["stage"] == "patch":
            context["toolResults"] = list(state["vue_tool_results"])
        if managed.get("feedback"):
            context["repairPatch"]["feedback"] = managed["feedback"]
        await emitter.emit("node_status", "repair", data={"status": "progress", "message": "正在按问题读取依赖并生成修复补丁。"})
        turn = await workflow.model.repair_patch(context)
        workflow._raise_if_cancelled(thread_id)
        logger.info("Vue managed patch model request_id=%s stage=%s issue_index=%d finish_reason=%s",
                    state["request_id"], managed["stage"], managed["issue_index"], turn.finish_reason)
        serialized = asdict(turn)
        visibility = serialized.pop("vue_visible_files", None)
        return {"vue_loop": {**loop, "turn": serialized,
                             "visible_files": dict(visibility) if isinstance(visibility, dict) else {}}}

    async def validate_turn(state):
        workflow._raise_if_cancelled(thread_id)
        loop = deepcopy(state["vue_loop"])
        managed, turn = loop["managed_patch"], loop["turn"]
        _raise_for_incomplete_model_turn(turn["finish_reason"])
        remaining = workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0)
        try:
            if (turn.get("vue_output_invalid") or turn.get("tool_calls") or turn.get("file_plan")
                    or turn.get("repair_plan") is not None or turn.get("completed_issue_index") is not None):
                raise ValueError("响应混入其他协议")
            payload = parse_patch_payload(turn.get("repair_patch"), managed["stage"])
            if managed["stage"] == "select":
                paths = payload["readFiles"]
                if not set(paths) <= set(managed["manifest"]):
                    raise ValueError("读取范围错误")
                if len(paths) >= remaining:
                    raise ValueError("读取没有保留写额度")
                calls = [{"name": "file_read", "arguments": {"relativeFilePath": path}} for path in paths]
                managed.update(read_files=list(paths), sources={}, stage="read")
            else:
                calls = patch_tools(payload, managed["sources"])
                if len(calls) > remaining:
                    raise ValueError("补丁工具额度不足")
                managed["stage"] = "write"
            # 所有参数先校验，后续工具逐个独立落检查点；失败批次不执行合法首项。
            calls = [{"name": call["name"], "arguments": validate_vue_tool_call(call["name"], call["arguments"])}
                     for call in calls]
        except ValueError:
            retries = loop.get("format_retries", 0)
            logger.warning("Vue managed patch rejected request_id=%s stage=%s retry=%d",
                           state["request_id"], state["vue_loop"]["managed_patch"]["stage"], retries)
            if retries >= 2:
                raise ValueError("VUE_REPAIR_PLAN_INVALID: 托管修复响应不符合当前阶段、范围或精确补丁要求") from None
            # 丢弃本轮局部阶段推进，纠偏次数跨合法轮次保留。
            loop = deepcopy(state["vue_loop"])
            loop["managed_patch"]["feedback"] = (
                "上一轮未执行。select仅返回清单内1至4个唯一readFiles，并至少保留一个写工具；"
                "patch仅返回patches，最多两个已读文件，old非空且在依次替换时恰好出现一次，new须产生实际变化。"
                "禁止工具、计划、问题下标和完成声明，所有内容必须匹配当前阶段及剩余额度。"
            )
            loop.update(format_retries=retries + 1, turn={}, next_step="managed_model")
            return {"vue_loop": loop}
        managed.pop("feedback", None)
        usage = dict(state.get("token_usage", {}))
        for key, value in turn["token_usage"].items():
            usage[key] = usage.get(key, 0) + value
        loop.update(turn={}, pending_tools=calls, tool_cursor=0, next_step="execute_tool",
                    batch_has_successful_write=False)
        return {"vue_loop": loop, "finish_reason": turn["finish_reason"], "token_usage": usage}

    async def continue_loop(state):
        workflow._raise_if_cancelled(thread_id)
        loop = deepcopy(state["vue_loop"])
        managed = loop["managed_patch"]
        item = state["vue_tool_results"][-1]
        path = item["arguments"]["relativeFilePath"]
        if managed["stage"] == "read":
            if not is_complete_file_read(item) or not item["result"]["content"]:
                raise InputReviewError("VUE_CONTEXT_BUDGET_EXCEEDED", "托管修复未取得完整非空源码，本轮停止。")
            managed["sources"][path] = item["result"]["content"]
        elif item["result"].get("ok") is not True:
            # 未确认写入不能推进；前一文件可能已变更，不能宣称补丁事务或回滚。
            raise ValueError("VUE_REPAIR_WORKSET_STALLED: 托管补丁写入未明确成功，本轮停止")
        if loop["tool_cursor"] < len(loop["pending_tools"]):
            loop["next_step"] = "execute_tool"
        elif managed["stage"] == "read":
            managed["stage"] = "patch"
            loop.update(pending_tools=[], tool_cursor=0, next_step="managed_model")
        else:
            # 成功写入只完成尝试，后续构建/Reviewer才决定质量；没有模型完成声明。
            managed["issue_index"] += 1
            has_next_repair = state.get("repair_count", workflow.settings.max_repair_attempts) < workflow.settings.max_repair_attempts
            reserve = NEXT_REPAIR_TOOL_RESERVE if has_next_repair else REPAIR_TOOL_RESERVE
            ready = loop["image_used"] and all(p in loop["written_files"] for p in loop["file_plan"])
            done = managed["issue_index"] == len(managed["issues"])
            low = workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0) <= reserve
            if done or (low and ready):
                if not ready:
                    raise ValueError("VUE_IMAGE_USAGE_MISSING: 托管补丁后图片或待写文件要求未满足")
                next_step = "finish"
            else:
                next_step = "managed_model"
            managed.update(stage="select", read_files=[], sources={})
            loop.update(pending_tools=[], tool_cursor=0, batch_has_successful_write=False, next_step=next_step)
        return {"vue_loop": loop}

    return {"managed_model": model_turn, "managed_validate": validate_turn}, continue_loop
