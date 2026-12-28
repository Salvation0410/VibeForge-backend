"""生成和修复共用的多节点 Vue 工具子图，不创建独立 saver 或运行时客户端。"""

from collections.abc import Hashable
from datetime import UTC, datetime

from langgraph.graph import END, START, StateGraph

from ai_service.orchestration.nodes.common import complete_node, start_node
from ai_service.orchestration.subgraphs.schemas import (
    GenerationInput,
    GenerationOutput,
    RepairInput,
    RepairOutput,
    RepairState,
)
from ai_service.orchestration.vue_tool_loop import VueLoopState, create_vue_loop_nodes, initial_progress
from ai_service.orchestration.vue_repair_workset import initial_repair_work
from ai_service.orchestration.vue_managed_patch import initial_managed_patch


def vue_recursion_limit(settings) -> int:
    """每工具最多四步，额外容纳有限规划/图片/截断重试和父图修复调度。"""
    return (settings.vue_max_tool_calls * 4 + 64) * (settings.max_repair_attempts + 1) + 32


def build_vue_tool_subgraph(
    workflow,
    emitter,
    thread_id,
    terminal,
    *,
    node="vue_agent",
    interrupt_after=None,
    invoke_model=None,
    call_id_prefix=None,
    legacy=False,
):
    """私有轮次状态留在子图命名空间；调试断点不在生产入口开放。"""

    async def initialize(state: GenerationInput | RepairInput):
        await start_node(workflow, emitter, thread_id, terminal, node, state)
        # 将完整历史移到独立通道，模型轮次和进度节点不再重写稳定上下文。
        context = {key: value for key, value in state["context"].items() if key != "toolResults"}
        tool_results = list(state["context"].get("toolResults", []))
        count = state.get("repair_count", 0) + (node == "repair" and not legacy)
        if node == "repair" and not legacy:
            # 新阶段重置了规划和重试计数，模型反馈也须同步清除；工具历史与业务约束仍完整保留。
            for key in (
                "planningFeedback",
                "batchRetryFeedback",
                "vueFormatFeedback",
                "repairReadFeedback",
                "repairPlanFeedback",
                "repairWork",
            ):
                context.pop(key, None)
            context.update(
                codeGenType=state["code_gen_type"],
                repairCount=count,
                validation=state.get("validation"),
                build=state.get("build"),
            )
            if feedback := state.get("repair_feedback"):
                context["qualityReview"] = {"repairFeedback": feedback}
        prefix = call_id_prefix or (
            f"{state['request_id']}:vue-repair:{count}" if node == "repair" else f"{state['request_id']}:vue-generate"
        )
        progress = initial_progress(context, prefix, datetime.now(UTC).isoformat())
        # 只在正式首次生成保留已确认的依赖全文；修复/普通修改/legacy不改变既有工作集协议。
        progress["dependency_context_enabled"] = (
            node == "vue_agent" and not legacy and context.get("currentArtifact", {}).get("exists") is False
        )
        progress["modify_batch_context_enabled"] = (
            node == "vue_agent" and not legacy and context.get("currentArtifact", {}).get("exists") is True
        )
        progress["dependency_sources"] = {}
        progress.update(
            initial_handoff_enabled=progress["dependency_context_enabled"],
            initial_confirmed_files=[],
            initial_visible_repeats=0,
        )
        if node == "repair" and not legacy:
            progress["repair_work"] = initial_repair_work(state.get("repair_issues"), state.get("repair_file_manifest"))
            if progress["repair_work"] and callable(getattr(workflow.model, "repair_patch", None)):
                progress["managed_patch"] = initial_managed_patch(
                    progress["repair_work"], state.get("repair_source_sizes", {})
                )
                progress["repair_work"] = {}
        return {
            "context": context,
            "repair_count": count,
            "token_usage": {},
            "finish_reason": None,
            "vue_tool_results": tool_results,
            "vue_loop": progress,
        }

    async def finish(state: VueLoopState):
        workflow._raise_if_cancelled(thread_id)
        update = {
            "context": {**state["context"], "toolResults": list(state["vue_tool_results"])},
            "tool_call_count": state.get("tool_call_count", 0),
            "finish_reason": state.get("finish_reason"),
            "token_usage": state.get("token_usage", {}),
        }
        if node == "repair" and not legacy:
            if "repair_count" not in state:
                raise KeyError("repair_count")
            update.update(
                context={
                    key: value
                    for key, value in update["context"].items()
                    if key not in {"qualityReview", "repairReadFeedback", "repairPlanFeedback", "repairWork"}
                },
                build={},
                repair_count=state["repair_count"],
                repair_feedback="",
            )
        else:
            update["artifact"] = "\n".join(state["vue_loop"]["content_parts"])
        await complete_node(
            workflow,
            emitter,
            thread_id,
            terminal,
            node,
            {**state, **update},
            datetime.fromisoformat(state["vue_loop"]["started_at"]),
        )
        # 出口已将历史和文本组装进公共字段，清空私有副本避免末尾检查点重复保存。
        return {
            **update,
            "vue_tool_results": [],
            "vue_loop": {**state["vue_loop"], "content_parts": [], "dependency_sources": {}},
        }

    # 仅阶段输出回传父图；vue_loop、待执行参数和游标均不泄漏。
    is_repair = node == "repair" and not legacy
    builder = StateGraph(
        VueLoopState,
        input_schema=RepairInput if is_repair else GenerationInput,
        output_schema=RepairOutput if is_repair else GenerationOutput,
    )
    if is_repair:
        builder.add_node("initialize", initialize, input_schema=RepairInput)
    else:
        builder.add_node("initialize", initialize, input_schema=GenerationInput)
    for name, action in create_vue_loop_nodes(
        workflow,
        emitter,
        thread_id,
        node,
        invoke_model=invoke_model,
        repair_read_guard=is_repair,
        repair_write_guard=is_repair,
        repair_budget_guard=is_repair,
        modify_budget_guard=node == "vue_agent" and not legacy,
    ).items():
        builder.add_node(name, action)
    builder.add_node("finish", finish)
    builder.add_edge(START, "initialize")
    builder.add_conditional_edges(
        "initialize",
        lambda state: "managed_model" if state["vue_loop"].get("managed_patch") else "model_turn",
        {"managed_model": "managed_model", "model_turn": "model_turn"},
    )
    builder.add_edge("model_turn", "validate_turn")
    builder.add_edge("managed_model", "managed_validate")
    destinations: dict[Hashable, str] = {
        "execute_tool": "execute_tool",
        "model_turn": "model_turn",
        "finish": "finish",
        "managed_model": "managed_model",
    }
    builder.add_conditional_edges("validate_turn", lambda state: state["vue_loop"]["next_step"], destinations)
    builder.add_conditional_edges("managed_validate", lambda state: state["vue_loop"]["next_step"], destinations)
    builder.add_edge("execute_tool", "continue_loop")
    builder.add_conditional_edges("continue_loop", lambda state: state["vue_loop"]["next_step"], destinations)
    builder.add_edge("finish", END)
    return builder.compile(interrupt_after=list(interrupt_after) if interrupt_after else None)


def build_repair_subgraph(static_repair, vue_repair):
    """保留验证图的 repair 调度名，让静态修复和 Vue 工具图各自执行。"""
    builder = StateGraph(RepairState, input_schema=RepairInput, output_schema=RepairOutput)
    builder.add_node("static_repair", static_repair, input_schema=RepairInput)
    builder.add_node("vue_repair", vue_repair, input_schema=RepairInput)
    builder.add_conditional_edges(
        START, lambda state: "vue_repair" if state["code_gen_type"] == "VUE_PROJECT" else "static_repair"
    )
    builder.add_edge("static_repair", END)
    builder.add_edge("vue_repair", END)
    return builder.compile()
