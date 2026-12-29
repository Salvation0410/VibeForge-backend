"""Vue 工具图节点；所有恢复所需的轮次数据均保存为可序列化私有状态。"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from typing import Any, Literal, TYPE_CHECKING, TypedDict

from ai_service.models.tool_contract import validate_vue_tool_call
from ai_service.models.vue_dependencies import record_dependency_sources, ordered_pending_files
from ai_service.orchestration.vue_initial_handoff import (
    initial_handoff_ready,
    initial_history_ready,
    initial_reserve_ready,
    record_initial_result,
)
from ai_service.orchestration.routing import _raise_for_incomplete_model_turn
from ai_service.orchestration.repair_progress import vue_snapshot_fingerprint
from ai_service.orchestration.vue_read_stall import (
    repair_reads_stalled,
    read_repetition_stats,
    phase_has_successful_write,
    record_visible_read,
)
from ai_service.orchestration.vue_budget import (
    NEXT_REPAIR_TOOL_RESERVE,
    REPAIR_READ_BATCH_LIMIT,
    REPAIR_TOOL_RESERVE,
    budget_counts,
    is_complete_file_read,
    log_vue_projection_rejection,
)
from ai_service.orchestration.subgraphs.schemas import RepairState
from ai_service.orchestration.repair_diagnostics import save_repair_failure
from ai_service.models.input_review import InputContextBudgetError, InputReviewError
from ai_service.models.vue_context import VueContextBudgetError
from ai_service.models.vue_plan_diagnostics import plan_rejection_snapshot
from ai_service.orchestration.vue_repair_feedback import repair_plan_feedback
from ai_service.orchestration.vue_edit_prewrite import MODIFY_READ_FEEDBACK, existing_edit_prewrite_action
from ai_service.orchestration.vue_managed_patch import create_managed_patch_nodes
from ai_service.orchestration.vue_repair_workset import (
    RepairPlanError,
    repair_work_payload,
    prepare_work_turn,
    record_work_result,
    finish_work_batch,
    require_write_after_reads,
)

if TYPE_CHECKING:
    from ai_service.orchestration.workflow import GenerationWorkflow

logger = logging.getLogger(__name__)


class PendingTool(TypedDict):
    """已经过批次校验的工具，参数结构由各工具契约约束。"""

    name: str
    arguments: dict[str, Any]


class ToolHistoryEntry(TypedDict):
    """本轮新写入的历史条目，不对旧记录推断缺失字段。"""

    toolCallId: str
    tool: str
    result: dict[str, Any]
    arguments: dict[str, Any]


class VueStageFields(TypedDict, total=False):
    """由子图入口或后续批次按需补充，基础初始化和旧检查点允许缺失。"""

    managed_patch: dict[str, Any]
    dependency_context_enabled: bool
    dependency_sources: dict[str, Any]
    initial_handoff_enabled: bool
    initial_confirmed_files: list[str]
    initial_visible_repeats: int
    modify_batch_context_enabled: bool
    modify_visibility_known: bool
    modify_omitted_read_streak: int
    modify_omitted_batches: int


class VueLoopProgress(VueStageFields):
    """单个生成/修复阶段的进度；ordinal 只在新阶段初始化，恢复不得重置。"""

    content_parts: list[str]
    ordinal: int
    retry_count: int
    format_retries: int
    batch_limit: int
    file_plan: list[str]
    written_files: list[str]
    planning_turns: int
    image_retries: int
    image_used: bool
    turn: dict[str, Any]
    pending_tools: list[PendingTool]
    tool_cursor: int
    next_step: Literal["execute_tool", "model_turn", "managed_model", "finish"]
    call_id_prefix: str
    started_at: str
    batch_has_successful_write: bool
    write_fingerprints: list[str]
    successful_write: bool
    read_only_batches: int
    prewrite_warning: bool
    prewrite_warning_ordinal: int
    prewrite_warning_visible_total: int
    visible_files: dict[str, str]
    visible_repeat_count: int
    visible_repeat_total: int
    omitted_reread_count: int
    repair_work: dict[str, Any]
    plan_rejection: dict[str, Any]
    modify_prewrite_warning: bool
    modify_prewrite_warning_visible_total: int
    latest_batch_size: int


class VueLoopState(RepairState):
    """私有字段仅存在于 Vue 子图命名空间，不回传父图。"""

    vue_loop: VueLoopProgress
    vue_tool_results: list[dict[str, Any]]


def initial_progress(context: dict[str, Any], prefix: str, started_at: str) -> VueLoopProgress:
    return {
        "content_parts": [],
        "ordinal": 0,
        "retry_count": 0,
        "format_retries": 0,
        "batch_limit": 2,
        "file_plan": [],
        "written_files": [],
        "planning_turns": 0,
        "image_retries": 0,
        # 仅显式可选素材豁免用图门禁；旧检查点缺字段或未知值继续执行原检查。
        "image_used": (
            context.get("imageUsagePolicy") == "optional"
            or bool(context.get("imageAssetsApplied"))
            or not bool(context.get("imageAssets"))
        ),
        "turn": {},
        "pending_tools": [],
        "tool_cursor": 0,
        "next_step": "model_turn",
        "call_id_prefix": prefix,
        "started_at": started_at,
        "batch_has_successful_write": False,
        "write_fingerprints": [],
        "successful_write": False,
        "read_only_batches": 0,
        "prewrite_warning": False,
        "prewrite_warning_ordinal": 0,
        "prewrite_warning_visible_total": 0,
        "visible_files": {},
        "visible_repeat_count": 0,
        "visible_repeat_total": 0,
        "omitted_reread_count": 0,
        "repair_work": {},
        "plan_rejection": {},
        "modify_prewrite_warning": False,
        "modify_prewrite_warning_visible_total": 0,
        "latest_batch_size": 0,
    }


def _postwrite_reason(
    *, remaining: int, has_next_repair: bool, read_batches: int
) -> Literal["NEXT_REPAIR_RESERVE", "LOW_TOOL_BUDGET", "READ_BATCH_LIMIT"] | None:
    """只处理已满足交验资格的完整批次，额度原因优先于连续读原因。"""
    reserve = NEXT_REPAIR_TOOL_RESERVE if has_next_repair else REPAIR_TOOL_RESERVE
    if remaining <= reserve:
        return "NEXT_REPAIR_RESERVE" if has_next_repair else "LOW_TOOL_BUDGET"
    if read_batches >= REPAIR_READ_BATCH_LIMIT:
        return "READ_BATCH_LIMIT"
    return None


def create_vue_loop_nodes(
    workflow: GenerationWorkflow,
    emitter,
    thread_id: str,
    node: str,
    *,
    invoke_model=None,
    repair_read_guard=False,
    repair_write_guard=False,
    repair_budget_guard=False,
    modify_budget_guard=False,
):
    """生成和修复仅在模型入口不同，批次规则和工具执行路径完全共用。"""
    managed_nodes, managed_continue = create_managed_patch_nodes(workflow, emitter, thread_id)

    def log_budget(state, loop, *, reason, requested_count=0):
        counts = budget_counts(state["vue_tool_results"], loop["call_id_prefix"])
        repeats = read_repetition_stats(state["vue_tool_results"], loop["call_id_prefix"])
        # 终态摘要可能停在上个已完成节点，失败现场必须使用子图真实累计数。
        log = logger.warning if reason in {"TOOL_BUDGET_EXHAUSTED", "PREWRITE_READ_STALLED"} else logger.info
        log(
            "Vue tool budget request_id=%s node=%s reason=%s repair_count=%d tool_count=%d "
            "read_count=%d write_count=%d other_count=%d phase_tool_count=%d "
            "phase_read_count=%d phase_write_count=%d phase_other_count=%d "
            "remaining=%d requested_count=%d read_batches=%d repeated_read_count=%d visible_repeat_count=%d omitted_reread_count=%d",
            state["request_id"],
            node,
            reason,
            state.get("repair_count", 0),
            state.get("tool_call_count", 0),
            counts["read_count"],
            counts["write_count"],
            counts["other_count"],
            counts["phase_tool_count"],
            counts["phase_read_count"],
            counts["phase_write_count"],
            counts["phase_other_count"],
            max(0, workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0)),
            requested_count,
            loop.get("read_only_batches", 0),
            repeats["total"],
            loop.get("visible_repeat_total", 0),
            loop.get("omitted_reread_count", 0),
        )

    async def model_turn(state: VueLoopState):
        workflow._raise_if_cancelled(thread_id)
        context, loop = state["context"], state["vue_loop"]
        model_context = {
            **context,
            "toolResults": list(state["vue_tool_results"]),
            "vueGeneration": {
                # 模型调用无隐式对话记忆，必须明确告知已完成规划，避免每轮重新执行“首次规划”。
                "phase": "write_files"
                if loop["file_plan"]
                # 首次生成的基线仍为空，但修复面对的是本请求刚写入的项目，不能重新提示首次规划。
                else (
                    "modify_files"
                    if node == "repair" or context.get("currentArtifact", {}).get("exists")
                    else "plan_files"
                ),
                "maxToolCallsPerTurn": loop["batch_limit"],
                "remainingToolCalls": workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0),
                "filePlan": list(loop["file_plan"]),
                "writtenFiles": list(loop["written_files"]),
                "pendingFiles": [path for path in loop["file_plan"] if path not in loop["written_files"]],
                "retryCount": loop["retry_count"],
            },
        }
        if repair_budget_guard and state.get("pending_targets") and loop.get("successful_write"):
            # 只更新本次模型看到的清单。已写不代表正确，交验仍按原始目标全部复核。
            outstanding = [p for p in state.get("pending_targets", []) if p not in loop["written_files"]]
            model_context["qualityReview"] = {
                "repairFeedback": (
                    "本轮只剩以下目标尚未写入，不要重复已执行的替换，补改后交验：" + ", ".join(outstanding)
                    if outstanding
                    else "本轮明确目标已写入，请交验。"
                )
            }
        if loop.get("dependency_context_enabled", False):
            pending = ordered_pending_files(model_context["vueGeneration"]["pendingFiles"])
            model_context["vueGeneration"].update(pendingFiles=pending, nextWriteFiles=pending[: loop["batch_limit"]])
            model_context["vueDependencyContext"] = {
                "version": 1,
                "sources": loop.get("dependency_sources", {}),
                "latestBatchSize": loop.get("latest_batch_size", 0),
            }
        if loop.get("modify_batch_context_enabled", False):
            model_context["_modifyLatestBatchSize"] = loop.get("latest_batch_size", 0)
        if loop.get("repair_work"):
            model_context["repairWork"] = repair_work_payload(loop["repair_work"])
        if loop.get("modify_prewrite_warning", False) and not loop.get("successful_write", False):
            # 仅注入当前模型消息，避免把临时纠偏带入父图、Reviewer或下个阶段。
            model_context["modifyReadFeedback"] = MODIFY_READ_FEEDBACK
        await emitter.emit(
            "node_status",
            node,
            data={
                "status": "progress",
                "message": f"正在生成项目文件，已写入 {len(loop['written_files'])} 个文件。",
            },
        )
        started = asyncio.get_running_loop().time()
        try:
            if invoke_model is not None:
                turn = await invoke_model(model_context)
            elif node == "repair":
                turn = await workflow.model.repair(state.get("artifact", ""), model_context)
            else:
                turn = await workflow.model.generate("VUE_PROJECT", model_context)
        except (VueContextBudgetError, InputContextBudgetError) as exc:
            log_vue_projection_rejection(
                logger, exc, request_id=state["request_id"], node=node, tool_count=state.get("tool_call_count", 0)
            )
            raise
        workflow._raise_if_cancelled(thread_id)
        logger.info(
            "Vue model turn request_id=%s node=%s finish_reason=%s output_tokens=%s elapsed_ms=%d tools=%d",
            state["request_id"],
            node,
            turn.finish_reason,
            turn.token_usage.get("output_tokens"),
            int((asyncio.get_running_loop().time() - started) * 1000),
            len(turn.tool_calls),
        )
        # 完整响应与待执行工具使用普通字典，避免 checkpoint 依赖模型类反序列化。
        serialized = asdict(turn)
        visibility = serialized.pop("vue_visible_files", None)
        return {
            "vue_loop": {
                **loop,
                "turn": serialized,
                "visible_files": dict(visibility) if isinstance(visibility, dict) else {},
                "modify_visibility_known": isinstance(visibility, dict),
            }
        }

    async def validate_turn(state: VueLoopState):
        workflow._raise_if_cancelled(thread_id)
        loop = {**state["vue_loop"]}
        context = {**state["context"]}
        turn = loop["turn"]
        calls = turn["tool_calls"]
        truncated = (turn["finish_reason"] or "").upper() in {"LENGTH", "MAX_TOKENS"}
        oversized = len(calls) > loop["batch_limit"]
        if truncated or oversized:
            if loop["retry_count"] >= 2:
                if truncated:
                    _raise_for_incomplete_model_turn(turn["finish_reason"])
                raise ValueError("VUE_TOOL_BATCH_LIMIT_EXCEEDED: Vue tool batch is too large")
            loop.update(retry_count=loop["retry_count"] + 1, batch_limit=1, next_step="model_turn", turn={})
            context["batchRetryFeedback"] = (
                "上一轮响应未执行。每轮只返回一个完整文件工具调用；按repairWork缩小当前repairPlan，禁止改用首次filePlan。"
                if loop.get("repair_work")
                else "上一轮响应未执行。请每轮只返回一个完整文件工具调用；过大的文件先拆分组件并更新 filePlan。"
            )
            return {"vue_loop": loop, **({"context": context} if context != state["context"] else {})}
        _raise_for_incomplete_model_turn(turn["finish_reason"])
        if turn.get("vue_output_invalid"):
            # 无效响应整轮丢弃；计数跨成功轮次保留，避免不消耗工具的格式重试无限循环。
            retries = loop.get("format_retries", 0)
            if retries >= 2:
                raise ValueError("VUE_MODEL_INVALID_OUTPUT: Vue 工具响应格式错误，请重新生成")
            loop.update(format_retries=retries + 1, next_step="model_turn", turn={})
            # 既有工程多处替换易在工具对象边界拼错 JSON。缩小本阶段后续批次，不占用超批重试次数。
            if loop.get("modify_batch_context_enabled", False) and not loop["file_plan"]:
                loop["batch_limit"] = 1
            context["vueFormatFeedback"] = (
                "上一轮格式错误，未执行任何工具。只返回一个完整 JSON 对象，禁止在 JSON 前后添加说明或输出多段 JSON。"
                + (
                    "按repairWork使用content、repairPlan、toolCalls或单独completedIssueIndex；禁止首次filePlan。"
                    if loop.get("repair_work")
                    else "使用 content、filePlan、toolCalls 字段；按 pendingFiles 继续写入，每轮遵守 maxToolCallsPerTurn。"
                )
            )
            logger.warning(
                "Vue invalid model output request_id=%s node=%s retry=%d", state["request_id"], node, retries + 1
            )
            return {"vue_loop": loop, "context": context}
        work_action = None
        if loop.get("repair_work"):
            try:
                work, work_action = prepare_work_turn(loop["repair_work"], turn)
                require_write_after_reads(
                    work,
                    calls,
                    remaining_tools=(workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0)),
                )
            except RepairPlanError as exc:
                retries = loop.get("format_retries", 0)
                diagnostic = plan_rejection_snapshot(exc.reason, loop["repair_work"], turn, retries)
                # 失败节点不会提交局部loop，终止现场随受控异常交给原摘要出口。
                exc.plan_rejection = diagnostic
                try:
                    logger.warning(
                        "Vue repair plan rejected request_id=%s node=%s repair_count=%d tool_count=%d diagnostic=%s",
                        state["request_id"],
                        node,
                        state.get("repair_count", 0),
                        state.get("tool_call_count", 0),
                        diagnostic,
                    )
                except Exception:
                    pass
                if retries >= 2:
                    raise
                loop.update(format_retries=retries + 1, next_step="model_turn", turn={}, plan_rejection=diagnostic)
                # 仅采用已接受工作集；被拒新计划的局部写入标记不具有效力。
                context["repairPlanFeedback"] = repair_plan_feedback(exc.reason, loop["repair_work"])
                return {"vue_loop": loop, "context": context}
            loop["repair_work"] = work
            # 旧拒绝反馈在有效响应后失效，不能诱导下一问题继续执行前一阶段的声明。
            context.pop("repairPlanFeedback", None)
        # 当前响应已被接受，后续无关异常不能带上上轮拒绝现场；旧checkpoint缺字段也可接续。
        loop["plan_rejection"] = {}
        usage = dict(state.get("token_usage", {}))
        for key, value in turn["token_usage"].items():
            usage[key] = usage.get(key, 0) + value
        update = {"finish_reason": turn["finish_reason"], "token_usage": usage}
        if turn["content"]:
            loop["content_parts"] = [*loop["content_parts"], turn["content"]]
            await emitter.emit("content_delta", node, data={"content": turn["content"]})
        planning = False
        if turn["file_plan"]:
            loop["file_plan"] = list(turn["file_plan"])
            if not calls and any(path not in loop["written_files"] for path in loop["file_plan"]):
                loop["planning_turns"] += 1
                if loop["planning_turns"] > 3:
                    raise ValueError("VUE_FILE_PLAN_LIMIT_EXCEEDED: too many planning-only turns")
                planning = True
                context["planningFeedback"] = (
                    "文件规划已收到。下一轮必须调用 file_write 写入 pendingFiles 中尚未完成的文件，不要再次仅返回文件规划；全部写入后才可结束。"
                )
        if work_action == "continue":
            loop["next_step"] = "model_turn"
        elif planning:
            loop["next_step"] = "model_turn"
        elif not calls:
            if repair_read_guard and loop.get("prewrite_warning", False) and not loop.get("successful_write", False):
                log_budget(state, loop, reason="PREWRITE_READ_STALLED")
                raise ValueError("VUE_REPAIR_READ_STALLED: 重复读取纠偏后未成功写入，不能宣告修复完成")
            if not loop["image_used"]:
                if loop["image_retries"] >= 2:
                    raise ValueError("VUE_IMAGE_USAGE_MISSING: searched images were not written into the page")
                loop["image_retries"] += 1
                context["imageUsageFeedback"] = (
                    "尚未将 imageAssets 中的真实图片 URL 写入页面。请在合适的首屏/卡片中使用图片，完成后再结束。"
                )
                loop["next_step"] = "model_turn"
            else:
                if any(path not in loop["written_files"] for path in loop["file_plan"]):
                    raise ValueError("VUE_FILE_PLAN_INCOMPLETE: planned Vue files were not written")
                loop["next_step"] = "finish"
        else:
            if state.get("tool_call_count", 0) + len(calls) > workflow.settings.vue_max_tool_calls:
                log_budget(state, loop, reason="TOOL_BUDGET_EXHAUSTED", requested_count=len(calls))
                raise ValueError("VUE_TOOL_CALL_LIMIT_EXCEEDED: Vue file tool budget exhausted")
            # 必须先整批校验，第二个工具无效时也不允许执行第一个。
            loop["pending_tools"] = [
                {"name": call["name"], "arguments": validate_vue_tool_call(call["name"], call["arguments"])}
                for call in calls
            ]
            loop.update(tool_cursor=0, next_step="execute_tool", batch_has_successful_write=False)
        # 工具已转成校验后的列表，不重复保存同一批大体积文件参数。
        loop["turn"] = {}
        if context != state["context"]:
            update["context"] = context
        return {**update, "vue_loop": loop}

    async def execute_tool(state: VueLoopState):
        workflow._raise_if_cancelled(thread_id)
        loop = {**state["vue_loop"]}
        call = loop["pending_tools"][loop["tool_cursor"]]
        arguments = call["arguments"]
        ordinal = loop["ordinal"] + 1
        tool_call_id = f"{loop['call_id_prefix']}:{ordinal}"
        result = await workflow._invoke_tool(
            emitter,
            node,
            call["name"],
            {**arguments, "codeGenType": state["code_gen_type"]},
            state["app_id"],
            state["request_id"],
            tool_call_id,
        )
        if loop.get("dependency_context_enabled", False):
            loop["dependency_sources"] = record_dependency_sources(
                loop.get("dependency_sources", {}), call["name"], arguments, result, tool_call_id
            )
        loop = record_visible_read(
            loop, {"tool": call["name"], "arguments": arguments, "result": result}, state["vue_tool_results"]
        )
        loop = record_initial_result(loop, {"tool": call["name"], "arguments": arguments, "result": result})
        if loop.get("repair_work"):
            loop["repair_work"] = record_work_result(loop["repair_work"], {"tool": call["name"], "result": result})
        entry: ToolHistoryEntry = {
            "toolCallId": tool_call_id,
            "tool": call["name"],
            "result": result,
            # 路径用于关联读取与后续修改，禁止将写入源码复制进历史参数。
            "arguments": {
                key: value
                for key, value in arguments.items()
                if key in {"relativeFilePath", "relativeDirPath", "query"}
            },
        }
        tool_results = [*state["vue_tool_results"], entry]
        context = state["context"]
        update = {}
        written_files = set(loop["written_files"])
        if call["name"] in {"file_write", "file_modify"} and result.get("ok") is True:
            # 只有明确成功的写入才值得在整批结束后取证，未知结果不作为触发依据。
            loop["batch_has_successful_write"] = True
            loop["successful_write"] = True
        if call["name"] in {"file_write", "file_modify"} and result.get("ok", True):
            written_files.add(arguments["relativeFilePath"])
            # 只认可成功写入源码的 URL，模型文字和搜索结果不能代表已配图。
            if any(
                asset["url"] in arguments.get("content", arguments.get("newContent", ""))
                for asset in context.get("imageAssets", [])
            ):
                loop["image_used"] = True
                if not context.get("imageAssetsApplied"):
                    update["context"] = {**context, "imageAssetsApplied": True}
        loop.update(ordinal=ordinal, tool_cursor=loop["tool_cursor"] + 1, written_files=sorted(written_files))
        return {
            **update,
            "vue_loop": loop,
            "vue_tool_results": tool_results,
            "tool_call_count": state.get("tool_call_count", 0) + 1,
        }

    async def continue_loop(state: VueLoopState):
        workflow._raise_if_cancelled(thread_id)
        if state["vue_loop"].get("managed_patch"):
            return await managed_continue(state)
        loop = {**state["vue_loop"]}
        # 原始产物基线决定普通修改资格；首次生成的成功写入不改变此基线。
        budget_guard = repair_budget_guard or (
            modify_budget_guard and state["context"].get("currentArtifact", {}).get("exists") is True
        )
        if loop["tool_cursor"] < len(loop["pending_tools"]):
            loop["next_step"] = "execute_tool"
        else:
            batch = loop["pending_tools"]
            if loop.get("dependency_context_enabled", False) or loop.get("modify_batch_context_enabled", False):
                # 只在整批真实工具完成后更新；部分执行的checkpoint不推断新批次已结束。
                loop["latest_batch_size"] = len(batch)
            if loop.get("repair_work"):
                loop["repair_work"] = finish_work_batch(
                    loop["repair_work"], state["vue_tool_results"][-len(batch) :] if batch else []
                )
            # 只在完整纯读批次结束后纠偏，不丢弃已请求工具，也不将旧候选直接交回验证。
            prewrite = repair_read_guard and batch and all(call["name"] == "file_read" for call in batch)
            if (
                prewrite
                and not loop.get("successful_write", False)
                and not phase_has_successful_write(
                    state["vue_tool_results"],
                    loop["call_id_prefix"],
                )
            ):
                repeated = loop.get("visible_repeat_count", 0)
                if repeated >= 4:
                    if not loop.get("prewrite_warning", False):
                        loop.update(
                            prewrite_warning=True,
                            prewrite_warning_ordinal=loop["ordinal"],
                            prewrite_warning_visible_total=loop.get("visible_repeat_total", 0),
                        )
                        log_budget(state, loop, reason="PREWRITE_READ_WARNING")
                        context = {
                            **state["context"],
                            "repairReadFeedback": (
                                "本阶段已连续重复读取相同完整源码。请依据当前可见的最新结果修复具体问题，"
                                "核对事件发出方、中间转发、父级监听和状态更新的整条调用链；"
                                "不要为确认重复读取。确实缺少必要依赖时才读取新文件。修复后交回验证。"
                            ),
                        }
                        loop.update(pending_tools=[], tool_cursor=0, next_step="model_turn")
                        return {"vue_loop": loop, "context": context}
                    if loop.get("visible_repeat_total", 0) - loop.get("prewrite_warning_visible_total", 0) >= 4:
                        log_budget(state, loop, reason="PREWRITE_READ_STALLED")
                        raise ValueError("VUE_REPAIR_READ_STALLED: 修复持续重复读取且尚未成功写入，本轮已停止")
            if loop.get("modify_batch_context_enabled", False):
                # 含新信息、非读取或不完整结果的批次不能累计；旧检查点从零起算。
                loop["modify_omitted_batches"] = (
                    loop.get("modify_omitted_batches", 0) + 1
                    if batch and loop.get("modify_omitted_read_streak", 0) >= len(batch)
                    else 0
                )
            modify_action = existing_edit_prewrite_action(
                state,
                loop,
                enabled=modify_budget_guard and node == "vue_agent",
                max_tools=workflow.settings.vue_max_tool_calls,
                max_repairs=workflow.settings.max_repair_attempts,
            )
            if modify_action is not None:
                warning = modify_action in {"warn", "omitted_warn"}
                if warning:
                    loop.update(
                        modify_prewrite_warning=True,
                        modify_omitted_batches=0,
                        modify_prewrite_warning_visible_total=loop.get("visible_repeat_total", 0),
                    )
                reason = {
                    "warn": "MODIFY_PREWRITE_READ_WARNING",
                    "repeat": "MODIFY_PREWRITE_READ_LIMIT",
                    "omitted_warn": "MODIFY_PREWRITE_OMITTED_WARNING",
                    "omitted_limit": "MODIFY_PREWRITE_OMITTED_LIMIT",
                    "reserve": "MODIFY_PREWRITE_RESERVE",
                }[modify_action]
                log_budget(state, loop, reason=reason)
                loop.update(
                    pending_tools=[],
                    tool_cursor=0,
                    batch_has_successful_write=False,
                    next_step="model_turn" if warning else "finish",
                )
                return {"vue_loop": loop}
            if budget_guard:
                batch = loop["pending_tools"]
                results = state["vue_tool_results"][-len(batch) :] if batch else []
                # 新路径也计入读取开销；混合批次或不完整读取重新累计，不能跨写入累加。
                pure_reads = bool(batch) and all(call["name"] == "file_read" for call in batch)
                complete_reads = (
                    pure_reads and len(results) == len(batch) and all(is_complete_file_read(item) for item in results)
                )
                loop["read_only_batches"] = (
                    loop.get("read_only_batches", 0) + 1
                    if complete_reads and loop.get("successful_write", False)
                    else 0
                )
            write_cycle = False
            if repair_write_guard and loop.get("batch_has_successful_write", False):
                # 不进入模型历史；事件仅公开计数，失败沿原工具错误路径传播。
                snapshot = await workflow._invoke_tool(
                    emitter,
                    node,
                    "vue_source_snapshot",
                    {"codeGenType": state["code_gen_type"]},
                    state["app_id"],
                    state["request_id"],
                    f"{loop['call_id_prefix']}:source-snapshot:{loop['ordinal']}",
                    event_result=lambda result: {
                        key: result.get(key)
                        for key in (
                            "eligibleFileCount",
                            "includedFileCount",
                            "omittedFileCount",
                            "truncated",
                        )
                    },
                )
                workflow._raise_if_cancelled(thread_id)
                fingerprint = vue_snapshot_fingerprint(snapshot)
                previous = loop.get("write_fingerprints", [])
                if fingerprint is not None:
                    write_cycle = fingerprint in previous
                    if not write_cycle:
                        loop["write_fingerprints"] = [*previous, fingerprint]
            ready = loop["image_used"] and all(path in loop["written_files"] for path in loop["file_plan"])
            # 完整批次执行完才判断，不能跳过同批次后续写入；返回后仍须强制构建与审查。
            read_stall = (
                repair_read_guard
                and bool(loop["pending_tools"])
                and all(call["name"] == "file_read" for call in loop["pending_tools"])
                and repair_reads_stalled(state["vue_tool_results"], loop["call_id_prefix"])
            )
            budget_reason = None
            if budget_guard and ready and loop.get("successful_write", False):
                # 当前轮计数已由修复入口递增；缺失旧字段时不推断仍有下一轮修复机会。
                has_next_repair = (
                    state.get("repair_count", workflow.settings.max_repair_attempts)
                    < workflow.settings.max_repair_attempts
                )
                budget_reason = _postwrite_reason(
                    remaining=workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0),
                    has_next_repair=has_next_repair,
                    read_batches=loop.get("read_only_batches", 0),
                )
                # 仅正式末轮有明确未写目标时再给完整批次机会。写入记录只用于调度，最终仍核对摘要。
                if (
                    repair_budget_guard
                    and budget_reason == "LOW_TOOL_BUDGET"
                    and state.get("repair_count") == workflow.settings.max_repair_attempts
                    and workflow.settings.vue_max_tool_calls - state.get("tool_call_count", 0) >= 2
                    and loop.get("read_only_batches", 0) < REPAIR_READ_BATCH_LIMIT
                    and set(state.get("pending_targets", [])) - set(loop["written_files"])
                ):
                    budget_reason = None
            initial_reason = None
            if ready and loop.get("initial_handoff_enabled") is True:
                current = {**state, "vue_loop": loop}
                max_repairs = workflow.settings.max_repair_attempts
                if initial_handoff_ready(current, max_repairs=max_repairs):
                    initial_reason = "INITIAL_VISIBLE_READ_LIMIT"
                elif initial_reserve_ready(
                    current, max_tools=workflow.settings.vue_max_tool_calls, max_repairs=max_repairs
                ):
                    initial_reason = "INITIAL_NEXT_REPAIR_RESERVE"
                elif getattr(workflow.settings, "vue_initial_history_guard", False) and initial_history_ready(
                    current, max_repairs=max_repairs
                ):
                    initial_reason = "INITIAL_HISTORY_READ_LIMIT"
            reason = initial_reason or (
                "REPEATED_SOURCE_SNAPSHOT"
                if write_cycle
                else ("REPEATED_IDENTICAL_READS" if read_stall else budget_reason)
            )
            stalled = ready and reason is not None
            if stalled:
                log_budget(state, loop, reason=reason)
            loop.update(
                pending_tools=[],
                tool_cursor=0,
                batch_has_successful_write=False,
                next_step="finish" if stalled else "model_turn",
            )
        return {"vue_loop": loop}

    def observed(action):
        async def run(state):
            try:
                return await action(state)
            except (ValueError, InputReviewError) as exc:
                if repair_read_guard:
                    code = exc.code if isinstance(exc, InputReviewError) else str(exc).partition(":")[0]
                    await save_repair_failure(
                        workflow,
                        thread_id,
                        state,
                        code,
                        plan_rejection=exc.plan_rejection if isinstance(exc, RepairPlanError) else None,
                    )
                raise

        return run

    return {
        name: observed(action)
        for name, action in {
            "model_turn": model_turn,
            "validate_turn": validate_turn,
            "execute_tool": execute_tool,
            "continue_loop": continue_loop,
            **managed_nodes,
        }.items()
    }


async def run_vue_tool_loop(
    workflow: GenerationWorkflow, *, state, emitter, thread_id, node, call_id_prefix, invoke_model
):
    """兼容旧内部入口；主链路直接注册编译图以继承父图检查点。"""
    from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph, vue_recursion_limit

    graph = build_vue_tool_subgraph(
        workflow,
        emitter,
        thread_id,
        {},
        node=node,
        invoke_model=invoke_model,
        call_id_prefix=call_id_prefix,
        legacy=True,
    )
    result = await graph.ainvoke(state, config={"recursion_limit": vue_recursion_limit(workflow.settings)})
    return {"content": result.pop("artifact"), **result}
