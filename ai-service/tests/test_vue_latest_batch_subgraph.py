"""最新完整批次优先只改变首次生成投影，恢复及原验证仍由现有图负责。"""

from copy import deepcopy

import pytest

from ai_service.models.base import ModelTurn, ToolCall
from ai_service.models.vue_context import initial_visible_file_fingerprints, project_vue_context
from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
from ai_service.orchestration.vue_tool_loop import create_vue_loop_nodes, initial_progress
from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
from test_subgraphs import CleaningGraphCheckpoint
from test_vue_subgraph import initial, make_workflow


SOURCES = {"src/data.js": "d" * 11000, "src/App.vue": "a" * 7000, "src/Card.vue": "c" * 7000}


class BatchModel(FakeModel):
    async def generate(self, branch, context):
        self.calls.append(("generate", deepcopy(context)))
        history = context["toolResults"]
        if not history:
            return ModelTurn("写入", file_plan=list(SOURCES), tool_calls=[
                ToolCall("file_write", {"relativeFilePath": path, "content": SOURCES[path]})
                for path in list(SOURCES)[:2]])
        if len(history) == 2:
            return ModelTurn("写入", tool_calls=[ToolCall("file_write", {
                "relativeFilePath": "src/Card.vue", "content": SOURCES["src/Card.vue"]})])
        payload = project_vue_context(context, fits=lambda _: True)
        visible = initial_visible_file_fingerprints(payload)
        # 六批后主动结束，避免失败回归耗满工具预算掩盖可见性断言。
        return ModelTurn("核对", vue_visible_files=visible, tool_calls=[] if len(history) >= 15 else [
            ToolCall("file_read", {"relativeFilePath": path}) for path in ("src/App.vue", "src/Card.vue")])


class BatchGateway(FakeToolGateway):
    async def invoke(self, name, arguments, **kwargs):
        self.calls.append({"name": name, "arguments": arguments, **kwargs})
        if name == "file_read":
            return {"content": SOURCES[arguments["relativeFilePath"]]}
        return {"ok": True}


@pytest.mark.parametrize("resume", [False, True])
async def test_latest_batch_survives_checkpoint_and_yields_to_original_verification(settings, resume):
    model, gateway = BatchModel(), BatchGateway()
    checkpoint = CleaningGraphCheckpoint() if resume else MemoryCheckpoint()
    workflow = make_workflow(settings, model, checkpoint, gateway)
    emitter = EventEmitter("batch-context")
    config = {"configurable": {"thread_id": "42:batch-context"}, "recursion_limit": 300}
    graph = build_vue_tool_subgraph(workflow, emitter, "42:batch-context", {},
                                   interrupt_after=["continue_loop"] if resume else None)
    inputs = {**initial(), "context": {"currentArtifact": {"exists": False}}}
    if resume:
        graph.checkpointer = checkpoint.saver
        await graph.ainvoke(inputs, config)
        for _ in range(8):
            saved = await graph.aget_state(config)
            loop = saved.values["vue_loop"]
            if saved.values["tool_call_count"] == 5 and not loop["pending_tools"]:
                break
            await graph.ainvoke(None, config)
        else:
            pytest.fail("未到达首个完整双读批次")
        assert loop["latest_batch_size"] == 2
        graph = build_vue_tool_subgraph(workflow, emitter, "42:batch-context", {})
        graph.checkpointer = checkpoint.saver
        result = await graph.ainvoke(None, config)
    else:
        result = await graph.ainvoke(inputs, config)
    assert result["tool_call_count"] == 9
    assert len(result["context"]["toolResults"]) == 9
    assert len(gateway.calls) == 9
    assert "vue_loop" not in result and "latestBatchSize" not in str(result["context"])
    assert all("latestBatchSize" not in str(event.model_dump()) for event in emitter.events)


@pytest.mark.parametrize("exists,legacy", [(True, False), (False, True), (None, False)])
async def test_non_initial_entry_has_no_batch_priority_payload(settings, exists, legacy):
    model = FakeModel()
    workflow = make_workflow(settings, model, MemoryCheckpoint())
    graph = build_vue_tool_subgraph(workflow, EventEmitter("batch-context"), "42:batch-context", {}, legacy=legacy)
    await graph.ainvoke({**initial(), "context": {"currentArtifact": {"exists": exists}}})
    assert all("latestBatchSize" not in str(context) for _, context in model.calls)


@pytest.mark.parametrize("tools", [["file_read"], ["file_read", "file_read"], ["file_read", "file_write"]])
async def test_batch_marker_updates_only_after_complete_batch(settings, tools):
    workflow = make_workflow(settings, FakeModel(), MemoryCheckpoint())
    nodes = create_vue_loop_nodes(workflow, EventEmitter("batch-context"), "42:batch-context", "vue_agent")
    loop = initial_progress({}, "batch", "2026-11-27T00:00:00+00:00")
    # 模拟旧checkpoint缺少新字段：半批执行不得推断已完成的新批次。
    loop.pop("latest_batch_size")
    loop.update(dependency_context_enabled=True, pending_tools=[{"name": name} for name in tools],
                tool_cursor=0)
    state = {**initial(), "context": {}, "vue_loop": loop, "vue_tool_results": []}
    partial = await nodes["continue_loop"](state)
    assert "latest_batch_size" not in partial["vue_loop"]
    assert partial["vue_loop"]["next_step"] == "execute_tool"
    loop = {**loop, "tool_cursor": len(tools)}
    complete = await nodes["continue_loop"]({**state, "vue_loop": loop})
    assert complete["vue_loop"]["latest_batch_size"] == len(tools)


async def test_missing_old_checkpoint_batch_marker_is_conservative(settings):
    model = FakeModel()
    workflow = make_workflow(settings, model, MemoryCheckpoint())
    nodes = create_vue_loop_nodes(workflow, EventEmitter("batch-context"), "42:batch-context", "vue_agent")
    loop = initial_progress({}, "batch", "2026-11-27T00:00:00+00:00")
    loop.pop("latest_batch_size")
    loop.update(dependency_context_enabled=True, dependency_sources={})
    await nodes["model_turn"]({**initial(), "context": {}, "vue_loop": loop, "vue_tool_results": []})
    assert model.calls[-1][1]["context"]["vueDependencyContext"]["latestBatchSize"] == 0
