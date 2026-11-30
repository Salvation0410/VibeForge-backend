import pytest

from ai_service.models.input_review import InputReviewError
from ai_service.models.vue_context import project_vue_context
from test_openai_compatible import model_with_response, _vue_repair_history_context


def read(i, size):
    return {"toolCallId": str(i), "tool": "file_read", "arguments": {"relativeFilePath": f"src/private-{i}.vue"},
            "result": {"content": "密" * size}}


@pytest.mark.parametrize("size,fits,stage,reason", [
    (100, lambda p: False, "SUMMARIES", "MODEL_INPUT"),
    (9000, lambda p: True, "LATEST_RESULT", "HISTORY_BYTES"),
    (9000, lambda p: p["toolResults"][-1]["result"].get("contextOmitted"), "LATEST_RESULT", "HISTORY_AND_MODEL_INPUT"),
])
def test_required_latest_budget(size, fits, stage, reason):
    with pytest.raises(InputReviewError) as exc:
        project_vue_context({"toolResults": [read(0, size)]}, fits=fits)
    assert exc.value.code == "VUE_CONTEXT_BUDGET_EXCEEDED"
    assert (exc.value.stage, exc.value.reason) == (stage, reason)
    assert exc.value.history_limit == 24576
    assert (exc.value.history_bytes > exc.value.history_limit) == ("HISTORY" in reason)
    assert "private" not in str(exc.value) and "密" not in str(exc.value)


def test_active_workset_budget():
    reads = [read(0, 4600), read(1, 4600)]
    context = {"toolResults": reads, "repairWork": {"activePlan": {"files": [item["arguments"]["relativeFilePath"] for item in reads]}}}
    with pytest.raises(InputReviewError) as exc:
        project_vue_context(context, fits=lambda p: True)
    assert (exc.value.stage, exc.value.reason) == ("ACTIVE_WORKSET", "HISTORY_BYTES")


@pytest.mark.parametrize("history,stage", [([], "DEPENDENCY_BASE"), ([read(1, 9000)], "DEPENDENCY_LATEST_RESULT")])
def test_dependency_budget_measures_combined_envelope(history, stage):
    context = {"toolResults": history, "vueDependencyContext": {"sources": {}}}
    with pytest.raises(InputReviewError) as exc:
        project_vue_context(context, fits=lambda p: False if not history else bool(p["toolResults"][-1]["result"].get("contextOmitted")))
    assert exc.value.stage == stage
    assert exc.value.reason == ("HISTORY_AND_MODEL_INPUT" if history else "MODEL_INPUT")


async def test_adapter_records_actual_input_size(settings):
    model = model_with_response('{"content":"done","toolCalls":[]}')
    model._settings = settings.model_copy(update={"generation_max_tokens": 40960, "model_context_window_tokens": 65536,
                                                 "model_context_overhead_tokens": 4096})
    context = _vue_repair_history_context()
    context.update(build={"built": True}, qualityReview={"repairFeedback": "private user feedback"})
    with pytest.raises(InputReviewError) as exc:
        await model.repair("密" * 10000, context)
    assert exc.value.code == "VUE_CONTEXT_BUDGET_EXCEEDED"
    assert exc.value.input_bytes > exc.value.input_limit == 20480
    assert model._client.messages is None
    assert "private user feedback" not in str(exc.value)


@pytest.mark.parametrize("size,rejected", [(9200, False), (20000, True)])
async def test_workflow_logs_only_final_rejection_with_request_correlation(settings, caplog, size, rejected):
    from ai_service.orchestration.events import EventEmitter
    from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
    from conftest import MemoryCheckpoint
    from test_vue_subgraph import initial, make_workflow

    settings = settings.model_copy(update={"generation_max_tokens": 40960, "model_context_window_tokens": 65536,
                                          "model_context_overhead_tokens": 4096})
    model = model_with_response('{"content":"done","toolCalls":[]}')
    model._settings = settings
    context = _vue_repair_history_context()
    context.update(build={"built": True}, qualityReview={"repairFeedback": "private user feedback"})

    async def repair(_context):
        return await model.repair("x" * size, context)

    graph = build_vue_tool_subgraph(make_workflow(settings, model, MemoryCheckpoint()), EventEmitter("subgraph-test"),
                                   "42:subgraph-test", {}, node="repair", invoke_model=repair)
    if rejected:
        with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
            await graph.ainvoke(initial())
    else:
        await graph.ainvoke(initial())
    lines = [record.getMessage() for record in caplog.records if record.message.startswith("Vue context budget rejected")]
    assert len(lines) == int(rejected)
    if rejected:
        assert "request_id=subgraph-test node=repair stage=SUMMARIES reason=MODEL_INPUT" in lines[0]
        assert "history_limit=24576" in lines[0] and "input_limit=20480" in lines[0]
        assert "private user feedback" not in lines[0] and "src/" not in lines[0]
        assert model._client.messages is None
    else:
        assert "不能拿本页明细否定全量汇总" in model._client.messages[0].content


async def test_managed_graph_correlates_required_read_sizes(settings, caplog):
    from conftest import FakeModel
    from test_vue_managed_patch import FILES, ManagedGateway, ManagedModel, managed_graph, managed_input

    settings = settings.model_copy(update={"generation_max_tokens": 40960, "model_context_window_tokens": 200000,
                                          "model_context_overhead_tokens": 4096})
    adapter = model_with_response('{}')
    adapter._settings = settings

    class ManagedAdapterModel(ManagedModel):
        async def repair_patch(self, context):
            if context["repairPatch"]["stage"] == "select":
                return await super().repair_patch(context)
            return await adapter.repair_patch(context)

    model = ManagedAdapterModel()
    gateway = ManagedGateway()
    for path in FILES[:2]:
        gateway.sources[path] = "密" * 5000
    graph, _ = managed_graph(settings, model=model, gateway=gateway)
    with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        await graph.ainvoke(managed_input())
    assert adapter._client.messages is None
    assert "request_id=subgraph-test node=repair stage=MANAGED_READ_SET reason=HISTORY_BYTES tool_count=2" in caplog.text
    assert "input_limit=154944" in caplog.text and "密" not in caplog.text and FILES[0] not in caplog.text


def test_optional_history_omission_is_not_a_rejection(caplog):
    old, latest = read(0, 9000), read(1, 14)
    result = project_vue_context({"toolResults": [old, latest]}, fits=lambda _: True)
    assert result["toolResults"][0]["result"]["contextOmitted"] is True
    assert result["toolResults"][1] == latest
    assert "rejected" not in caplog.text


def test_log_does_not_allow_request_id_to_inject_fields(caplog):
    import logging
    from ai_service.models.input_review import InputContextBudgetError
    from ai_service.orchestration.vue_budget import log_vue_projection_rejection

    log_vue_projection_rejection(logging.getLogger(__name__), InputContextBudgetError(11, 10),
                                 request_id="fake\nprivate user content", node="vue_agent", tool_count=0)
    assert "request_id=UNAVAILABLE node=vue_agent stage=MODEL_REQUEST reason=MODEL_INPUT" in caplog.text
    assert "input_bytes=11 input_limit=10" in caplog.text and "private user content" not in caplog.text
