"""正式Vue修复的托管调度；模型不决定工具或完成推进。"""

import logging

import httpx
from ai_service.infrastructure.spring_tools import SpringToolProtocolError, SpringToolError, InvalidSpringToolRequest
from copy import deepcopy
from dataclasses import asdict

from ai_service.models.input_review import InputContextBudgetError, InputReviewError
from ai_service.models.tool_contract import validate_vue_tool_call, validate_tool_result, ToolContractValidationError
from ai_service.models.vue_context import (
    HISTORY_MESSAGE_BYTES, VueContextBudgetError, estimate_managed_read_bytes, source_message_bytes,
)
from ai_service.models.vue_patch import PatchMatchError, PatchOutputError, parse_patch_payload, patch_tools
from ai_service.orchestration.routing import _raise_for_incomplete_model_turn
from ai_service.orchestration.vue_budget import (
    is_complete_file_read, log_vue_projection_rejection, NEXT_REPAIR_TOOL_RESERVE, REPAIR_TOOL_RESERVE,
)

logger = logging.getLogger(__name__)
_PATCH_FEEDBACK = {
    "PATCH_SYNTAX": "候选存在语法错误，本批未写入。核对完整 SFC 标签、脚本及模板表达式，返回修正后的精确补丁。",
    "PATCH_JSON": "返回一个合法 JSON 对象，正确转义引号和换行。",
    "PATCH_FIELDS": "使用当前阶段要求的顶层字段，删除所有额外字段。",
    "PATCH_COUNT": "readFiles 必须是包含一至四个文件的数组。",
    "PATCH_ARRAY_TYPE": "patches 必须是 JSON 数组，而不是对象、字符串或 null。",
    "PATCH_ARRAY_EMPTY": "patches 不得为空；请提供实际改变源码的精确替换。",
    "PATCH_ARRAY_LIMIT": "patches 最多十二项；合并相邻可唯一匹配的替换，不要机械删除必要改动。",
    "WRITE_TARGETS": "writeFiles 必须包含 readFiles 中一至两个互不重复的路径。",
    "WRITE_TARGET_BUDGET": "读取数加写目标数不得超过剩余工具额度，请缩小读取集合。",
    "PATCH_TARGET_SCOPE": "patches 必须恰好覆盖已声明的 writeFiles；其他读取文件只作依赖，不得写入。",
    "READ_PATHS": "readFiles 只使用清单中的唯一相对路径。",
    "READ_SET_TOO_LARGE": "已选文件按已知源码大小估算超出读取预算。仍处理当前问题，只选最小必要的文件集合，并为工具字段留出空间。",
    "PATCH_ENTRY": "每项只含 path、old、new。新增代码时使用非空的现有片段作 old，并在 new 中保留该片段后插入新代码。",
    "PATCH_FILES": "补丁最多涉及两个已读文件。",
    "UNREAD_PATH": "目标文件不在本轮 readFiles 中。只修改已完整读取的文件。",
    "OLD_NOT_FOUND": "至少一个 old 与源码未逐字匹配。保留原缩进、换行和引号，并核对前序替换后的内容。",
    "OLD_NOT_UNIQUE": "至少一个 old 匹配多处。增加相邻上下文以唯一定位。",
}


def initial_managed_patch(work, sizes):
    return {"issues": work["issues"], "manifest": work["manifest"], "issue_index": 0,
            "stage": "select", "read_files": [], "write_files": [], "sources": {}, "source_sizes": dict(sizes)}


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
        # 缺私有字段的在途旧检查点保持原协议，不在补丁阶段猜测写目标。
        if "write_files" in managed:
            context["repairPatch"]["writeFiles"] = list(managed["write_files"])
        if managed["stage"] == "patch":
            # 托管批次的成功读取连续追加，检查点历史仍由原工具循环保存。
            context["toolResults"] = state["vue_tool_results"][-len(managed["read_files"]):]
        else:
            context["repairPatch"].update(knownSourceBytes=dict(managed.get("source_sizes", {})),
                                          historyLimitBytes=HISTORY_MESSAGE_BYTES)
        if managed.get("feedback"):
            context["repairPatch"]["feedback"] = managed["feedback"]
        await emitter.emit("node_status", "repair", data={"status": "progress", "message": "正在按问题读取依赖并生成修复补丁。"})
        try:
            turn = await workflow.model.repair_patch(context)
        except (VueContextBudgetError, InputContextBudgetError) as exc:
            log_vue_projection_rejection(logger, exc, request_id=state["request_id"], node="repair",
                                         tool_count=state.get("tool_call_count", 0))
            raise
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
        syntax_issues = []
        try:
            if (turn.get("vue_output_invalid") or turn.get("tool_calls") or turn.get("file_plan")
                    or turn.get("repair_plan") is not None or turn.get("completed_issue_index") is not None):
                raise PatchOutputError(turn.get("repair_patch_output_reason") or "PROTOCOL_OR_LIMIT")
            targets = managed.get("write_files")
            payload = parse_patch_payload(turn.get("repair_patch"), managed["stage"], write_targets=targets)
            if managed["stage"] == "select":
                paths = payload["readFiles"]
                if not set(paths) <= set(managed["manifest"]):
                    raise ValueError("读取范围错误")
                if len(paths) + (len(payload["writeFiles"]) if targets is not None else 1) > remaining:
                    raise PatchOutputError("WRITE_TARGET_BUDGET")
                # 已知估值已超限时，整批退回当前问题的选择阶段，避免消耗读取额度。
                if estimate_managed_read_bytes(paths, managed.get("source_sizes", {})) > HISTORY_MESSAGE_BYTES:
                    raise PatchOutputError("READ_SET_TOO_LARGE")
                calls = [{"name": "file_read", "arguments": {"relativeFilePath": path}} for path in paths]
                managed.update(read_files=list(paths), sources={}, stage="read")
                if targets is not None:
                    managed["write_files"] = list(payload["writeFiles"])
            else:
                calls = patch_tools(payload, managed["sources"])
                if len(calls) > remaining:
                    raise ValueError("补丁工具额度不足")
                managed["stage"] = "write"
            # 所有参数先校验，后续工具逐个独立落检查点；失败批次不执行合法首项。
            calls = [{"name": call["name"], "arguments": validate_vue_tool_call(call["name"], call["arguments"])}
                     for call in calls]
            if managed["stage"] == "write":
                # 直接调用私有网关；不把候选/诊断加入公开工具事件或模型工具历史。
                candidates = [{"path": call["arguments"]["relativeFilePath"],
                               "content": call["arguments"]["newContent"]} for call in calls]
                if any(len(item["content"]) > 12000 for item in candidates):
                    raise PatchOutputError("PATCH_FIELDS")
                try:
                    checked = await workflow.tool_gateway.invoke("vue_patch_validate",
                        {"codeGenType": "VUE_PROJECT", "candidates": candidates}, app_id=state["app_id"],
                        request_id=state["request_id"], tool_call_id="patch-check-" + str(state.get("tool_call_count", 0)))
                    validate_tool_result("vue_patch_validate", checked)
                except (ToolContractValidationError, SpringToolProtocolError, SpringToolError, InvalidSpringToolRequest, httpx.HTTPError):
                    raise InputReviewError("VUE_PATCH_CHECK_UNAVAILABLE", "候选语法检查协议不可用，本轮停止。") from None
                workflow._raise_if_cancelled(thread_id)
                if checked["status"] == "unavailable":
                    raise InputReviewError("VUE_PATCH_CHECK_UNAVAILABLE", "候选语法检查不可用，本轮停止。")
                syntax_issues = checked["issues"]
                if (checked["status"] == "ok") != (not syntax_issues) or any(
                        issue["file"] not in {candidate["path"] for candidate in candidates} for issue in syntax_issues):
                    raise InputReviewError("VUE_PATCH_CHECK_UNAVAILABLE", "候选语法检查协议不可用，本轮停止。")
                if syntax_issues:
                    raise PatchOutputError("PATCH_SYNTAX")
        except InputReviewError:
            # 环境不可用不是模型补丁格式错误，不消耗纠偏或尝试修复运行环境。
            raise
        except ValueError as exc:
            retries = loop.get("format_retries", 0)
            reason = (str(exc) if isinstance(exc, (PatchMatchError, PatchOutputError)) and str(exc) in _PATCH_FEEDBACK
                      else "PROTOCOL_OR_LIMIT")
            logger.warning("Vue managed patch rejected request_id=%s stage=%s retry=%d reason=%s",
                           state["request_id"], state["vue_loop"]["managed_patch"]["stage"], retries, reason)
            if retries >= 2:
                raise ValueError("VUE_REPAIR_PLAN_INVALID: 托管修复响应不符合当前阶段、范围或精确补丁要求") from None
            # 丢弃本轮局部阶段推进，纠偏次数跨合法轮次保留。
            loop = deepcopy(state["vue_loop"])
            managed_retry = loop["managed_patch"]
            scoped = "write_files" in managed_retry
            if reason in {"PATCH_FILES", "PATCH_TARGET_SCOPE"} and managed_retry["stage"] == "patch":
                target_rule = ("为全部已声明的 writeFiles 提供替换，其他文件仅作只读依赖。" if scoped else
                               "从已读文件中选择一到两个必须修改的文件，其余仅作只读依赖。")
                managed_retry["feedback"] = (
                    "上一轮因写目标范围不符，整批未执行。不重新选择或读取文件。" + target_rule +
                    "重新生成完整 JSON 对象，仅含 patches（最多十二条精确替换）。"
                    "每条只含 path、old、new；old 非空且唯一匹配，new 须产生实际变化。"
                    "不能机械删除必要的补丁来通过校验。"
                )
            else:
                stage_rule = (
                    "仅返回 readFiles 和 writeFiles，为全部写目标预留工具额度。" if scoped else
                    "仅返回 readFiles，至少预留一个写工具。"
                ) if managed_retry["stage"] == "select" else (
                    "仅返回 patches；old 在依次替换时恰好出现一次，new 须产生实际变化。"
                )
                managed_retry["feedback"] = "上一轮未执行。" + stage_rule + _PATCH_FEEDBACK.get(reason, "")
            if reason == "PATCH_SYNTAX":
                loop["managed_patch"]["feedback"] += "位置：" + "; ".join(
                    f'{issue["file"]}:{issue["line"]}:{issue["column"]} {issue["kind"]}' for issue in syntax_issues)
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
                logger.warning("Vue managed patch context rejected reason=INCOMPLETE_READ")
                raise InputReviewError("VUE_CONTEXT_BUDGET_EXCEEDED", "托管修复未取得完整非空源码，本轮停止。")
            content = item["result"]["content"]
            managed["sources"][path] = content
            managed.setdefault("source_sizes", {})[path] = source_message_bytes(content)
        elif item["result"].get("ok") is not True:
            # 未确认写入不能推进；前一文件可能已变更，不能宣称补丁事务或回滚。
            raise ValueError("VUE_REPAIR_WORKSET_STALLED: 托管补丁写入未明确成功，本轮停止")
        else:
            # 当前工具已明确成功，后续问题的估值应使用提交的全文。
            applied = loop["pending_tools"][loop["tool_cursor"] - 1]["arguments"]["newContent"]
            managed.setdefault("source_sizes", {})[path] = source_message_bytes(applied)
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
            if "write_files" in managed:
                managed["write_files"] = []
            loop.update(pending_tools=[], tool_cursor=0, batch_has_successful_write=False, next_step=next_step)
        return {"vue_loop": loop}

    return {"managed_model": model_turn, "managed_validate": validate_turn}, continue_loop
