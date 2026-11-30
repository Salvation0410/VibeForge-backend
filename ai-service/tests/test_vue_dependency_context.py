"""真实消息及子图恢复验证依赖源码可达；不把模型假响应当功能验收。"""

from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from ai_service.models.input_review import InputReviewError
from ai_service.models.vue_context import project_vue_context, _message_bytes, HISTORY_MESSAGE_BYTES
from ai_service.models.vue_dependencies import record_dependency_sources
from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
from conftest import MemoryCheckpoint, FakeToolGateway
from test_openai_compatible import model_with_response
from test_subgraphs import CleaningGraphCheckpoint
from test_vue_context import record
from test_vue_subgraph import initial, make_workflow

DATA = 'export const trend=[{value:120}];export const orders=[{id:"OD001",status:"pending",items:2,products:[{price:60,qty:2}]}]'
CHILD = '<script setup>defineProps({orders:{type:Array,required:true}});const emit=defineEmits(["view"])</script><template><button @click="emit(\'view\', orders[0].id)">详情</button></template>'


def context_with(sources, history=None):
    return {"prompt": "保留功能", "vueDependencyContext": {"version": 1, "sources": sources},
            "toolResults": history or [], "vueGeneration": {"phase": "write_files", "nextWriteFiles": ["src/App.vue"]}}


def sources_for(items):
    result = {}
    for path, content in items:
        result = record_dependency_sources(result, "file_write", {"relativeFilePath": path, "content": content}, {"ok": True}, path)
    return result


async def test_actual_provider_message_contains_written_exports_field_types_and_event_payload():
    sources = sources_for([("src/data.js", DATA), ("src/OrderTable.vue", CHILD)])
    context = context_with(sources, [record(1, "", "src/data.js", "file_write"), record(2, "", "src/OrderTable.vue", "file_write")])
    before = deepcopy(context)
    model = model_with_response('{"content":"done","toolCalls":[]}')
    await model.generate("VUE_PROJECT", context)
    payload = json.loads(model._client.messages[1].content)
    visible = {file["path"]: file["content"] for file in payload["vueDependencyContext"]["files"]}
    assert visible == {"src/data.js": DATA, "src/OrderTable.vue": CHILD}
    assert "sources" not in payload["vueDependencyContext"]
    assert all(file["origin"] == "file_write" for file in payload["vueDependencyContext"]["files"])
    assert all("content" not in record["arguments"] for record in payload["toolResults"])
    assert context == before


def test_dependency_projection_preserves_whole_sources_and_combined_json_limit():
    sources = sources_for([(f"src/data{i}.js", 'export const data="' + '中文\\"' * 1200 + '"') for i in range(4)])
    context = context_with(sources, [record(1, "newest", "src/App.vue")])
    before = deepcopy(context)
    result = project_vue_context(context, fits=lambda _: True)
    assert result["toolResults"][-1]["result"]["content"] == "newest"
    assert result["vueDependencyContext"]["omittedFiles"]
    assert result["vueDependencyContext"]["files"]
    for item in result["vueDependencyContext"]["files"]:
        assert item["content"] == sources[item["path"]]["content"]
    assert _message_bytes({"toolResults": result["toolResults"], "vueDependencyContext": result["vueDependencyContext"]}) <= HISTORY_MESSAGE_BYTES
    assert context == before


def test_real_input_budget_omits_whole_dependency_not_newest_tool():
    ctx = context_with(sources_for([("src/data.js", DATA)]), [record(1, "latest")])
    result = project_vue_context(ctx, fits=lambda payload: not payload.get("vueDependencyContext", {}).get("files"))
    assert result["vueDependencyContext"]["files"] == []
    assert result["vueDependencyContext"]["omittedFiles"] == ["src/data.js"]
    assert result["toolResults"][-1]["result"]["content"] == "latest"
    with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        project_vue_context(ctx, fits=lambda _: False)


def test_same_visible_read_not_duplicated_and_superseded_read_not_restored():
    history = [record(1, "STALE", "src/data.js"), record(2, "", "src/data.js", "file_write"), record(3, DATA, "src/data.js")]
    result = project_vue_context(context_with(sources_for([("src/data.js", DATA)]), history), fits=lambda _: True)
    assert not result["vueDependencyContext"]["files"] and not result["vueDependencyContext"]["omittedFiles"]
    assert result["toolResults"][0]["result"]["reason"] == "superseded"
    assert "STALE" not in json.dumps(result)


class SuccessOnlyGateway(FakeToolGateway):
    async def invoke(self, name, arguments, **kwargs):
        result = await super().invoke(name, arguments, **kwargs)
        # 生产写入仅返回确认及可选路径，不会回显带源码的调用参数。
        return {"ok": True} if name in {"file_write", "file_modify"} else result


class SequentialClient:
    def __init__(self):
        self.messages = []
    async def ainvoke(self, messages, **options):
        payload = json.loads(messages[1].content)
        self.messages.append(payload)
        index = len(self.messages)
        if index == 1:
            response = {"content": "规划", "filePlan": ["src/App.vue", "src/OrderTable.vue", "src/data.js"], "toolCalls": []}
        elif index in (2, 3, 4):
            path, source = [("src/data.js", DATA), ("src/OrderTable.vue", CHILD), ("src/App.vue", "<template>ok</template>")][index-2]
            response = {"content": "写入", "toolCalls": [{"name": "file_write", "arguments": {"relativeFilePath": path, "content": source}}]}
        else:
            response = {"content": "完成", "toolCalls": []}
        return SimpleNamespace(content=json.dumps(response), response_metadata={}, usage_metadata={})


@pytest.mark.parametrize("resume", [False, True])
async def test_full_subgraph_and_checkpoint_deliver_source_to_consumer_without_extra_tools(settings, resume):
    model = model_with_response("")
    client = model._client = SequentialClient()
    checkpoint = CleaningGraphCheckpoint() if resume else MemoryCheckpoint()
    workflow = make_workflow(settings, model, checkpoint, gateway=SuccessOnlyGateway())
    emitter = EventEmitter("subgraph-test")
    graph = build_vue_tool_subgraph(workflow, emitter, "42:subgraph-test", {}, interrupt_after=["execute_tool"] if resume else None)
    inputs = {**initial(), "context": {"currentArtifact": {"exists": False}, "imageUsagePolicy": "optional"}}
    config = {"configurable": {"thread_id": "42:subgraph-test"}, "recursion_limit": 200}
    if resume:
        graph.checkpointer = checkpoint.saver
        await graph.ainvoke(inputs, config)
        saved = await graph.aget_state(config)
        assert saved.values["vue_loop"]["dependency_sources"]["src/data.js"]["content"] == DATA
        graph = build_vue_tool_subgraph(workflow, emitter, "42:subgraph-test", {})
        graph.checkpointer = checkpoint.saver
        result = await graph.ainvoke(None, config)
    else:
        result = await graph.ainvoke(inputs, config)
    assert client.messages[1]["vueGeneration"]["nextWriteFiles"] == ["src/data.js", "src/OrderTable.vue"]
    visible = {file["path"]: file["content"] for file in client.messages[3]["vueDependencyContext"]["files"]}
    assert visible == {"src/data.js": DATA, "src/OrderTable.vue": CHILD}
    assert result["tool_call_count"] == 3
    assert "vueDependencyContext" not in result["context"] and "vue_loop" not in result
    assert all('"content": "export const' not in json.dumps(item, ensure_ascii=False) for item in result["context"]["toolResults"])
    assert all("vueDependencyContext" not in json.dumps(event.model_dump()) for event in emitter.events)
    if resume:
        assert not (await graph.aget_state(config)).values["vue_loop"]["dependency_sources"]


@pytest.mark.parametrize("exists,legacy", [(True, False), (False, True), (None, False)])
async def test_non_initial_or_unknown_baseline_does_not_enable_private_sources(settings, exists, legacy):
    model = model_with_response('{"content":"done","toolCalls":[]}')
    workflow = make_workflow(settings, model, MemoryCheckpoint())
    graph = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {}, legacy=legacy)
    context = {"currentArtifact": {"exists": exists}} if exists is not None else {}
    await graph.ainvoke({**initial(), "context": context})
    payload = json.loads(model._client.messages[1].content)
    assert "vueDependencyContext" not in payload and "vueDependencyPolicy" not in payload

async def test_real_adapter_checks_dependency_context_against_actual_small_input_budget():
    from ai_service.config import Settings
    model = model_with_response('{"content":"done","toolCalls":[]}')
    # 禁用输出预留扩大，只给依赖正文有限余量；不能用独立无限fits假装覆盖真实预算。
    model._settings = Settings(internal_bearer_token="test", model_context_window_tokens=34000,
                               generation_max_tokens=8000, model_context_overhead_tokens=4096)
    sources = sources_for([(f"src/data{i}.js", 'export const payload="' + "x" * 11000 + '"') for i in range(4)])
    context = context_with(sources, [record(1, "latest")])
    await model.generate("VUE_PROJECT", context)
    payload = json.loads(model._client.messages[1].content)
    assert payload["vueDependencyContext"]["omittedFiles"]
    assert payload["toolResults"][-1]["result"]["content"] == "latest"
    model._check_budget(model._client.messages, generation=True)


async def test_private_dependency_log_contains_counts_not_source_paths_or_payload(caplog):
    import logging
    model = model_with_response('{"content":"done","toolCalls":[]}')
    with caplog.at_level(logging.INFO):
        await model.generate("VUE_PROJECT", context_with(sources_for([("src/private-order-data.js", DATA)])))
    assert "file_count=1" in caplog.text and "shared_bytes=" in caplog.text
    assert "private-order-data" not in caplog.text and DATA not in caplog.text

@pytest.mark.parametrize("alias", ["src/./data.js", "src/nested/../data.js", "src\\data.js", "SRC/Data.JS", "src/data.js.", "src/data.js..", "src/data.js ", "src./data.js"])
async def test_alias_mutation_invalidates_both_dependency_and_old_history_in_final_messages(alias):
    sources = sources_for([("src/data.js", "export const value=12")])
    sources = record_dependency_sources(sources, "file_modify", {"relativeFilePath": alias, "oldContent": "12", "newContent": "13"}, {"ok": True}, "modify")
    assert not sources
    ctx = context_with(sources, [record(1, "export const value=12", "src/data.js"), record(2, "", alias, "file_modify")])
    model = model_with_response('{"content":"done","toolCalls":[]}')
    await model.generate("VUE_PROJECT", ctx)
    assert "value=12" not in model._client.messages[1].content
    assert ctx["toolResults"][0]["result"]["content"] == "export const value=12"


@pytest.mark.parametrize("tool,result", [("file_modify", {"ok": False}), ("file_write", {}), ("file_delete", {"ok": False}), ("file_read", {"content": "partial", "truncated": True})])
async def test_unknown_later_result_cannot_restore_older_read_as_dependency(tool, result):
    sources = sources_for([("src/data.js", "STALE_SECRET_SOURCE")])
    sources = record_dependency_sources(sources, tool, {"relativeFilePath": "src/data.js"}, result, "later")
    history = [record(1, "STALE_SECRET_SOURCE", "src/data.js"), {"toolCallId": "later", "tool": tool, "arguments": {"relativeFilePath": "src/data.js"}, "result": result}]
    ctx = context_with(sources, history)
    model = model_with_response('{"content":"done","toolCalls":[]}')
    await model.generate("VUE_PROJECT", ctx)
    assert "STALE_SECRET_SOURCE" not in model._client.messages[1].content
    assert ctx["toolResults"][0]["result"]["content"] == "STALE_SECRET_SOURCE"
