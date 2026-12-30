"""托管补丁只推进已尝试问题，质量仍由原构建和审查决定。"""

from copy import deepcopy

import pytest

from ai_service.models.vue_patch import parse_patch_payload, patch_tools
from ai_service.models.base import ModelTurn
from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
from test_subgraphs import CleaningGraphCheckpoint, request_for
from test_vue_subgraph import initial, make_workflow


FILES = ["src/App.vue", "src/data.js", "src/Chart.vue", "src/Table.vue"]
ISSUE = {"code": "FUNCTIONAL_ERROR", "summary": "数据绑定错误", "evidence": "父子数据不一致", "repair_hint": "修复实际绑定"}


@pytest.mark.parametrize("value", [
    {"readFiles": []}, {"readFiles": FILES + ["src/five.js"]},
    {"readFiles": [FILES[0], FILES[0]]}, {"readFiles": ["../x"]},
    {"readFiles": [FILES[0]], "completedIssueIndex": 0}, {"toolCalls": []},
])
def test_select_strict_schema(value):
    with pytest.raises(ValueError):
        parse_patch_payload(value, "select")


def test_four_reads_and_two_files_can_produce_exact_full_file_tools():
    assert parse_patch_payload({"readFiles": FILES}, "select")["readFiles"] == FILES
    sources = {FILES[0]: "hello bad\n", FILES[1]: "count=1"}
    payload = {"patches": [{"path": FILES[0], "old": "bad", "new": "good"},
                           {"path": FILES[1], "old": "1", "new": "2"}]}
    tools = patch_tools(parse_patch_payload(payload, "patch"), sources)
    assert tools == [{"name": "file_modify", "arguments": {"relativeFilePath": FILES[0],
                     "oldContent": "hello bad\n", "newContent": "hello good\n"}},
                     {"name": "file_modify", "arguments": {"relativeFilePath": FILES[1],
                     "oldContent": "count=1", "newContent": "count=2"}}]


@pytest.mark.parametrize("patches,sources", [
    ([], {FILES[0]: "a"}),
    ([{"path": FILES[0], "old": "", "new": "b"}], {FILES[0]: "a"}),
    ([{"path": FILES[0], "old": "a", "new": "a"}], {FILES[0]: "a"}),
    ([{"path": FILES[0], "old": "a", "new": "b"}], {FILES[0]: "aa"}),
    ([{"path": FILES[0], "old": "x", "new": "b"}], {FILES[0]: "a"}),
    ([{"path": FILES[1], "old": "a", "new": "b"}], {FILES[0]: "a"}),
    ([{"path": FILES[0], "old": "a", "new": "b"}, {"path": FILES[0], "old": "b", "new": "a"}], {FILES[0]: "a"}),
    ([{"path": p, "old": "a", "new": "b"} for p in FILES[:3]], {p: "a" for p in FILES}),
])
def test_invalid_patch_batch_never_produces_partial_tools(patches, sources):
    before = deepcopy(sources)
    with pytest.raises(ValueError):
        patch_tools(parse_patch_payload({"patches": patches}, "patch"), sources)
    assert sources == before


class ManagedModel(FakeModel):
    def __init__(self, *, read_files=None, bad_select=False, bad_patch=False, **kwargs):
        super().__init__(**kwargs)
        self.read_files = read_files or FILES[:2]
        self.bad_select, self.bad_patch = bad_select, bad_patch

    async def repair_patch(self, context):
        self.calls.append(("patch", deepcopy(context)))
        if context["repairPatch"]["stage"] == "select":
            paths = ["src/outside.js"] if self.bad_select else self.read_files
            payload = {"readFiles": paths}
            if "writeFiles" in context["repairPatch"]:
                payload["writeFiles"] = paths[:2]
        else:
            payload = {"patches": [{"path": path, "old": "不存在" if self.bad_patch else "old", "new": "new"}
                                   for path in self.read_files[:2]]}
        return ModelTurn("", repair_patch=payload, token_usage={"output_tokens": 1})


class ManagedGateway(FakeToolGateway):
    def __init__(self, fail_write=False, bad_read=False):
        super().__init__()
        self.sources = {p: "old " + p for p in FILES}
        self.fail_write, self.bad_read = fail_write, bad_read

    async def invoke(self, name, arguments, **kwargs):
        result = await super().invoke(name, arguments, **kwargs)
        if name == "vue_patch_validate":
            return {"version": 1, "status": "ok", "issues": []}
        if name == "file_read":
            return {"content": self.sources[arguments["relativeFilePath"]], **({"truncated": True} if self.bad_read else {})}
        if name == "file_modify":
            if self.fail_write:
                return {"ok": False}
            path = arguments["relativeFilePath"]
            assert self.sources[path] == arguments["oldContent"]
            self.sources[path] = arguments["newContent"]
            return {"ok": True}
        if name == "vue_source_snapshot":
            return {"files": [{"path": p, "content": c, "truncated": False} for p, c in self.sources.items()],
                    "eligibleFileCount": len(FILES), "includedFileCount": len(FILES), "omittedFileCount": 0, "truncated": False}
        return result


def managed_input(**overrides):
    return {**initial(), "repair_issues": [ISSUE], "repair_file_manifest": FILES,
            "context": {"prompt": "只修复数据绑定", "repairPlanFeedback": "过期反馈"}, **overrides}


def managed_graph(settings, model=None, gateway=None, checkpoint=None, **kwargs):
    workflow = make_workflow(settings, model or ManagedModel(), checkpoint or MemoryCheckpoint(), gateway or ManagedGateway())
    return build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {}, node="repair", **kwargs), workflow


async def test_managed_two_model_turns_four_tools_and_no_public_private_state(settings):
    model, gateway = ManagedModel(), ManagedGateway()
    graph, _ = managed_graph(settings, model, gateway)
    result = await graph.ainvoke(managed_input(tool_call_count=7))
    assert result["tool_call_count"] == 11 and result["repair_count"] == 1
    assert [c[1]["repairPatch"]["stage"] for c in model.calls] == ["select", "patch"]
    assert all("repairPlanFeedback" not in c[1] and "repairWork" not in c[1] for c in model.calls)
    assert "toolResults" not in model.calls[0][1]
    assert "managed_patch" not in result and "repairPatch" not in result["context"]
    assert len(result["context"]["toolResults"]) == 4
    assert all(gateway.sources[p].startswith("new") for p in FILES[:2])


@pytest.mark.parametrize("mode,expected", [("select", 0), ("patch", 2)])
async def test_rejected_batch_shared_two_retries_no_partial_write(settings, mode, expected):
    model, gateway = ManagedModel(bad_select=mode == "select", bad_patch=mode == "patch"), ManagedGateway()
    graph, _ = managed_graph(settings, model, gateway)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke(managed_input())
    assert len(gateway.calls) == expected
    assert not any(c["name"] == "file_modify" for c in gateway.calls)
    assert len(model.calls) == (3 if mode == "select" else 4)


def test_read_preflight_counts_escaped_source_and_envelope_with_unknown_sizes():
    from ai_service.models.vue_context import _message_bytes, estimate_managed_read_bytes, source_message_bytes

    paths = FILES[:2]
    content = '引号 " 和反斜杠 \\，下一行\n'
    expected = [{"toolCallId": "", "tool": "file_read", "arguments": {"relativeFilePath": path},
                 "result": {"content": content if path == paths[0] else ""}} for path in paths]
    assert estimate_managed_read_bytes(paths, {paths[0]: source_message_bytes(content)}) == _message_bytes(expected)


@pytest.mark.parametrize("shrink", [True, False])
async def test_oversized_selection_replans_before_reads(settings, shrink, caplog):
    from ai_service.models.vue_context import source_message_bytes

    class SelectingModel(ManagedModel):
        async def repair_patch(self, context):
            selection = context["repairPatch"]
            if shrink and selection["stage"] == "select" and selection.get("feedback"):
                self.read_files = FILES[:1]
            return await super().repair_patch(context)

    model = SelectingModel(read_files=FILES[:3])
    gateway = ManagedGateway()
    for path in FILES[:3]:
        gateway.sources[path] = "old " + "x" * 8300
    sizes = {path: source_message_bytes(gateway.sources[path]) for path in FILES[:3]}
    graph, _ = managed_graph(settings, model, gateway)
    state = managed_input(repair_source_sizes=sizes, tool_call_count=26)
    if shrink:
        result = await graph.ainvoke(state)
        assert result["tool_call_count"] == 28
        assert [call["name"] for call in gateway.calls] == ["file_read", "vue_patch_validate", "file_modify"]
        assert [context["repairPatch"]["stage"] for _, context in model.calls] == ["select", "select", "patch"]
        assert model.calls[1][1]["repairPatch"]["issue"] == ISSUE
    else:
        with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
            await graph.ainvoke(state)
        assert not gateway.calls
        assert len(model.calls) == 3
    assert "读取预算" in model.calls[1][1]["repairPatch"]["feedback"]
    assert "reason=READ_SET_TOO_LARGE" in caplog.text
    assert FILES[0] not in caplog.text and "xxxx" not in caplog.text


async def test_shared_budget_does_not_allow_reads_to_take_last_write_tool(settings):
    gateway = ManagedGateway()
    graph, _ = managed_graph(settings, gateway=gateway)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke(managed_input(tool_call_count=settings.vue_max_tool_calls - 2))
    assert not gateway.calls


@pytest.mark.parametrize("bad_read", [False, True])
async def test_unknown_read_or_failed_write_never_advances_issue(settings, bad_read):
    model, gateway = ManagedModel(), ManagedGateway(fail_write=not bad_read, bad_read=bad_read)
    graph, _ = managed_graph(settings, model, gateway)
    with pytest.raises(ValueError if not bad_read else Exception, match="VUE_REPAIR_WORKSET_STALLED|VUE_CONTEXT_BUDGET_EXCEEDED"):
        await graph.ainvoke(managed_input())
    assert len([c for c in gateway.calls if c["name"] == "file_modify"]) == (0 if bad_read else 1)
    assert len(model.calls) == (1 if bad_read else 2)


@pytest.mark.parametrize("target", ["read", "write"])
async def test_checkpoint_restores_after_first_tool_without_repeating_model_or_tool(settings, target):
    checkpoint, model, gateway = CleaningGraphCheckpoint(), ManagedModel(), ManagedGateway()
    graph, workflow = managed_graph(settings, model, gateway, checkpoint, interrupt_after=["execute_tool"])
    graph.checkpointer = checkpoint.saver
    config = {"configurable": {"thread_id": "42:subgraph-test"}, "recursion_limit": 200}
    await graph.ainvoke(managed_input(), config)
    if target == "write":
        await graph.ainvoke(None, config)
        await graph.ainvoke(None, config)
    saved = await graph.aget_state(config)
    assert saved.values["vue_loop"]["tool_cursor"] == 1
    assert saved.values["tool_call_count"] == (1 if target == "read" else 3)
    rebuilt = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {}, node="repair")
    rebuilt.checkpointer = checkpoint.saver
    result = await rebuilt.ainvoke(None, config)
    assert result["tool_call_count"] == 4
    assert len(model.calls) == 2
    assert len(gateway.calls) == len({c["toolCallId"] for c in gateway.calls}) == 5
    assert sum(c["name"] == "vue_patch_validate" for c in gateway.calls) == 1


async def test_cancel_after_first_write_keeps_second_write_unexecuted(settings):
    from ai_service.orchestration.cancellation import GenerationCancelled
    checkpoint, gateway = CleaningGraphCheckpoint(), ManagedGateway()
    graph, workflow = managed_graph(settings, gateway=gateway, checkpoint=checkpoint, interrupt_after=["execute_tool"])
    graph.checkpointer = checkpoint.saver
    config = {"configurable": {"thread_id": "42:subgraph-test"}, "recursion_limit": 200}
    await graph.ainvoke(managed_input(), config)
    await graph.ainvoke(None, config)
    await graph.ainvoke(None, config)
    workflow.cancellations.cancel("42:subgraph-test")
    with pytest.raises(GenerationCancelled):
        await graph.ainvoke(None, config)
    assert len([c for c in gateway.calls if c["name"] == "file_modify"]) == 1


async def test_parent_still_rebuilds_reviews_and_has_unique_terminal(settings):
    from ai_service.models.single_quality_review import SingleReviewResult
    model, gateway = ManagedModel(reviews=[SingleReviewResult(verdict="REPAIR", issues=[ISSUE]), True]), ManagedGateway()
    events = await make_workflow(settings, model, MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    assert events[-1].type == "completed"
    assert sum(e.type in {"completed", "failed"} for e in events) == 1
    assert sum(c[0] == "patch" for c in model.calls) == 2
    from ai_service.models.vue_context import source_message_bytes
    selection = next(context["repairPatch"] for kind, context in model.calls if kind == "patch")
    assert selection["knownSourceBytes"] == {path: source_message_bytes("old " + path) for path in FILES}
    assert selection["historyLimitBytes"] == 24 * 1024
    assert sum(c["name"] == "project_build" for c in gateway.calls) == 2
    assert sum(c[0] == "review" for c in model.calls) == 2
    assert "managed_patch" not in str([e.model_dump() for e in events])


async def test_partial_source_repair_rebuilds_before_selecting_remaining_files(settings):
    import json

    from ai_service.models.single_quality_review import SingleReviewResult

    paths = [f"src/branches/b{i:02}.js" for i in range(1, 5)]
    gateway = ManagedGateway()
    gateway.sources = {p: f"export default {{stock: {i}, active: true}}" for i, p in enumerate(paths)}
    snapshots = []

    class BranchModel(ManagedModel):
        async def review(self, artifact, context):
            # 依据本轮审查实际收到的源码判定，避免预排 PASS 掩盖快照过期或漏写。
            sources = {item["path"]: item["content"] for item in json.loads(artifact)["files"]}
            pending = [p for p in paths if sources[p].endswith("active: true}")]
            snapshots.append(pending)
            self.read_files = pending[:2]
            if pending:
                return SingleReviewResult(verdict="REPAIR", issues=[dict(ISSUE, evidence="、".join(pending))])
            return True

        async def repair_patch(self, context):
            if context["repairPatch"]["stage"] == "select":
                return await super().repair_patch(context)
            return ModelTurn("", repair_patch={"patches": [
                {"path": p, "old": "active: true", "new": "active: false"} for p in self.read_files
            ]})

    events = await make_workflow(settings, BranchModel(), MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    assert snapshots == [paths, paths[2:], []]
    assert [c["name"] for c in gateway.calls if c["name"] in {"project_build", "file_modify"}] == [
        "project_build", "file_modify", "file_modify", "project_build", "file_modify", "file_modify", "project_build",
    ]
    assert gateway.sources == {p: f"export default {{stock: {i}, active: false}}" for i, p in enumerate(paths)}
    assert events[-1].type == "completed"


async def test_adapter_pins_complete_workset_and_uses_strict_separate_prompt():
    import json
    from test_openai_compatible import model_with_response
    model = model_with_response('{"patches":[{"path":"src/App.vue","old":"old","new":"new"}]}')
    context = {"prompt": "只修数据", "repairPatch": {"stage": "patch", "readFiles": FILES[:2]},
               "toolResults": [{"toolCallId": str(i), "tool": "file_read", "arguments": {"relativeFilePath": p},
                                "result": {"content": "old " + p}} for i, p in enumerate(FILES[:2])]}
    turn = await model.repair_patch(context)
    assert turn.repair_patch and not turn.tool_calls
    from ai_service.models.vue_context import file_content_fingerprint
    assert turn.vue_visible_files == {p: file_content_fingerprint("old " + p) for p in FILES[:2]}
    system, human = model._client.messages
    assert "只返回一个JSON对象" in system.content and "repairPlan=" not in system.content
    assert [i["result"]["content"] for i in json.loads(human.content)["toolResults"]] == ["old " + p for p in FILES[:2]]
    model._client.response_content = '{"patches":[],"toolCalls":[]}'
    assert (await model.repair_patch(context)).vue_output_invalid


async def test_adapter_refuses_over_budget_complete_workset():
    from test_openai_compatible import model_with_response
    model = model_with_response('{}')
    with pytest.raises(Exception, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        await model.repair_patch({"repairPatch": {"stage": "patch", "readFiles": FILES}, "toolResults": [
            {"toolCallId": str(i), "tool": "file_read", "arguments": {"relativeFilePath": p},
             "result": {"content": "中" * 4000}} for i, p in enumerate(FILES)]})
    assert model._client.messages is None


async def test_workflow_advances_current_issue_only_after_successful_patch(settings):
    class TwoIssues(ManagedModel):
        async def repair_patch(self, context):
            self.calls.append(("patch", deepcopy(context)))
            index = 0 if context["repairPatch"]["issue"]["summary"] == ISSUE["summary"] else 1
            path = FILES[index]
            payload = ({"readFiles": [path], "writeFiles": [path]} if context["repairPatch"]["stage"] == "select" else
                       {"patches": [{"path": path, "old": "old", "new": "newer"}]})
            return ModelTurn("", repair_patch=payload)
    model, gateway = TwoIssues(), ManagedGateway()
    graph, _ = managed_graph(settings, model, gateway)
    result = await graph.ainvoke(managed_input(repair_issues=[ISSUE, {**ISSUE, "summary": "第二问题"}]))
    assert [c[1]["repairPatch"]["issue"]["summary"] for c in model.calls] == [ISSUE["summary"]] * 2 + ["第二问题"] * 2
    assert result["tool_call_count"] == 4
    assert len(result["context"]["toolResults"]) == 4
    assert [c["name"] for c in gateway.calls] == ["file_read", "vue_patch_validate", "file_modify"] * 2
    from ai_service.models.vue_context import source_message_bytes
    assert model.calls[2][1]["repairPatch"]["knownSourceBytes"] == {FILES[0]: source_message_bytes(gateway.sources[FILES[0]])}
    assert model.calls[3][1]["toolResults"] == [result["context"]["toolResults"][2]]


async def test_patch_entire_batch_invalid_if_second_file_does_not_match(settings):
    class Mixed(ManagedModel):
        async def repair_patch(self, context):
            turn = await super().repair_patch(context)
            if context["repairPatch"]["stage"] == "patch":
                turn.repair_patch["patches"][1]["old"] = "missing"
            return turn
    gateway = ManagedGateway()
    graph, _ = managed_graph(settings, Mixed(), gateway)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke(managed_input())
    assert not any(c["name"] == "file_modify" for c in gateway.calls)


async def test_model_cancellation_propagates_before_tool_execution(settings):
    from ai_service.orchestration.cancellation import GenerationCancelled
    class CancelModel(ManagedModel):
        async def repair_patch(self, context):
            raise GenerationCancelled()
    graph, workflow = managed_graph(settings, CancelModel())
    with pytest.raises(GenerationCancelled):
        await graph.ainvoke(managed_input())
    assert not workflow.tool_gateway.calls


async def test_old_tool_summaries_do_not_consume_managed_workset_budget():
    import json
    from test_openai_compatible import model_with_response

    model = model_with_response('{}')
    previous = [{"toolCallId": str(i), "tool": "file_read",
                 "arguments": {"relativeFilePath": "src/" + "x" * 230 + str(i) + ".vue"},
                 "result": {"content": "旧源码"}} for i in range(45)]
    reads = [{"toolCallId": "latest", "tool": "file_read",
              "arguments": {"relativeFilePath": FILES[0]}, "result": {"content": "中" * 5000}}]
    context = {"repairPatch": {"stage": "patch", "readFiles": FILES[:1]}, "toolResults": previous + reads}
    before = deepcopy(context)
    await model.repair_patch(context)
    assert json.loads(model._client.messages[1].content)["toolResults"] == reads
    assert context == before


@pytest.mark.parametrize("reason, chars, use_prompt, window", [
    ("HISTORY_BYTES", 4200, False, 80000),
    ("MODEL_INPUT", 3900, True, 65536),
    ("HISTORY_AND_MODEL_INPUT", 4200, True, 65536),
])
async def test_managed_budget_logs_fixed_reason_without_private_text(settings, caplog, reason, chars, use_prompt, window):
    from ai_service.models.input_review import InputReviewError
    from test_openai_compatible import model_with_response

    model = model_with_response('{}')
    model._settings = settings.model_copy(update={"generation_max_tokens": 40960, "model_context_window_tokens": window})
    with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        await model.repair_patch({"prompt": "私有需求" * 1000 if use_prompt else "", "repairPatch": {"stage": "patch", "readFiles": FILES[:2]},
                                  "toolResults": [{"toolCallId": str(i), "tool": "file_read",
                                                   "arguments": {"relativeFilePath": p},
                                                   "result": {"content": "中" * chars}} for i, p in enumerate(FILES[:2])]})
    assert model._client.messages is None
    assert f"reason={reason}" in caplog.text
    assert FILES[0] not in caplog.text and "私有需求" not in caplog.text and "中中" not in caplog.text


def test_overlapping_patch_targets_are_not_unique():
    with pytest.raises(ValueError):
        patch_tools({"patches": [{"path": FILES[0], "old": "aa", "new": "b"}]}, {FILES[0]: "aaa"})


async def test_patch_does_not_reuse_historical_read_when_current_read_is_incomplete(caplog):
    from ai_service.models.input_review import InputReviewError
    from test_openai_compatible import model_with_response

    model = model_with_response('{}')
    read = {"toolCallId": "historical", "tool": "file_read", "arguments": {"relativeFilePath": FILES[0]},
            "result": {"content": "old"}}
    truncated = {**read, "toolCallId": "current", "result": {"content": "new", "truncated": True}}
    with pytest.raises(InputReviewError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        await model.repair_patch({"repairPatch": {"stage": "patch", "readFiles": FILES[:1]},
                                  "toolResults": [read, truncated]})
    assert model._client.messages is None
    assert "reason=INCOMPLETE_READ_SET" in caplog.text

@pytest.mark.parametrize(('path', 'old', 'source', 'reason'), [
    (FILES[1], 'secret', 'secret', 'UNREAD_PATH'),
    (FILES[0], 'secret', 'old', 'OLD_NOT_FOUND'),
    (FILES[0], 'secret', 'secret secret', 'OLD_NOT_UNIQUE'),
])
def test_patch_match_failure_reports_only_fixed_reason(path, old, source, reason):
    from ai_service.models.vue_patch import PatchMatchError

    with pytest.raises(PatchMatchError) as error:
        patch_tools({'patches': [{'path': path, 'old': old, 'new': 'updated'}]}, {FILES[0]: source})
    assert str(error.value) == reason

async def test_syntax_rejects_entire_two_file_batch_then_corrects_without_extra_repair(settings):
    class SyntaxGateway(ManagedGateway):
        def __init__(self):
            super().__init__()
            self.checks = 0
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if name == "vue_patch_validate":
                self.checks += 1
                assert len(arguments["candidates"]) == 2
                assert all(self.sources[p].startswith("old") for p in FILES[:2])
                if self.checks == 1:
                    return {"version": 1, "status": "failed", "issues": [
                        {"file": FILES[1], "kind": "SCRIPT", "line": 1, "column": 2}]}
            return result
    gateway, model = SyntaxGateway(), ManagedModel()
    graph, _ = managed_graph(settings, model, gateway)
    result = await graph.ainvoke(managed_input())
    assert result["tool_call_count"] == 4 and result["repair_count"] == 1
    assert gateway.checks == 2
    assert [c["name"] for c in gateway.calls] == ["file_read", "file_read", "vue_patch_validate", "vue_patch_validate", "file_modify", "file_modify"]
    feedback = model.calls[-1][1]["repairPatch"]["feedback"]
    assert "src/data.js:1:2 SCRIPT" in feedback and "未写入" in feedback
    assert len(model.calls) == 3


@pytest.mark.parametrize("response", [
    {"version": 1, "status": "unavailable", "issues": []},
    {"ok": True},
    {"version": 1, "status": "failed", "issues": []},
    {"version": 1, "status": "failed", "issues": [{"file": "src/outside.vue", "kind": "SFC", "line": 1, "column": 1}]},
])
async def test_preflight_unavailable_or_bad_protocol_never_writes_or_retries_model(settings, response):
    class BrokenGateway(ManagedGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            return response if name == "vue_patch_validate" else result
    gateway, model = BrokenGateway(), ManagedModel()
    graph, _ = managed_graph(settings, model, gateway)
    with pytest.raises(Exception, match="候选语法检查"):
        await graph.ainvoke(managed_input())
    assert len(model.calls) == 2
    assert not any(c["name"] == "file_modify" for c in gateway.calls)
    assert all(gateway.sources[p].startswith("old") for p in FILES)


async def test_preflight_cancellation_propagates_without_write(settings):
    import asyncio
    class CancelGateway(ManagedGateway):
        async def invoke(self, name, arguments, **kwargs):
            if name == "vue_patch_validate":
                raise asyncio.CancelledError()
            return await super().invoke(name, arguments, **kwargs)
    gateway = CancelGateway()
    graph, _ = managed_graph(settings, gateway=gateway)
    with pytest.raises(asyncio.CancelledError):
        await graph.ainvoke(managed_input())
    assert not any(c["name"] == "file_modify" for c in gateway.calls)

async def test_repeated_invalid_syntax_exhausts_existing_format_budget_with_zero_writes(settings):
    class SyntaxGateway(ManagedGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if name == "vue_patch_validate":
                return {"version": 1, "status": "failed", "issues": [{"file": FILES[0], "kind": "SFC", "line": 57, "column": 3}]}
            return result
    gateway, model = SyntaxGateway(), ManagedModel()
    graph, _ = managed_graph(settings, model, gateway)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke(managed_input())
    assert len(model.calls) == 4
    assert sum(c["name"] == "vue_patch_validate" for c in gateway.calls) == 3
    assert not any(c["name"] == "file_modify" for c in gateway.calls)


@pytest.mark.parametrize("corrects", [True, False])
async def test_patch_file_limit_retry_reuses_reads_without_partial_write(settings, corrects, caplog):
    import json

    from test_openai_compatible import model_with_response

    gateway = ManagedGateway()
    baseline = dict(gateway.sources)
    adapter = model_with_response("")
    writes = [{"path": path, "old": "old", "new": "new"} for path in FILES[:3]]

    class ScriptedModel(ManagedModel):
        async def repair_patch(self, context):
            self.calls.append(("patch", deepcopy(context)))
            request = context["repairPatch"]
            if request["stage"] == "select":
                payload = {"readFiles": FILES, "writeFiles": FILES[:2]}
            else:
                # 包括纠偏请求在内，成功返回前不得预检、写入或重复读取。
                assert [c["name"] for c in gateway.calls] == ["file_read"] * 4
                assert gateway.sources == baseline
                assert request["issue"] == ISSUE and request["readFiles"] == FILES
                assert request["remainingToolCalls"] == settings.vue_max_tool_calls - 4
                payload = {"patches": writes[:2] if corrects and "feedback" in request else writes}
            adapter._client.response_content = json.dumps(payload)
            turn = await adapter.repair_patch(context)
            if len(payload.get("patches", [])) == 3:
                assert turn.vue_output_invalid and turn.repair_patch is None
                assert turn.repair_patch_output_reason == "PATCH_FILES"
            if "feedback" in request:
                message = json.loads(adapter._client.messages[-1].content)
                assert request["feedback"] == message["repairPatch"]["feedback"]
            return turn

    model = ScriptedModel()
    graph, _ = managed_graph(settings, model, gateway)
    if corrects:
        result = await graph.ainvoke(managed_input())
        assert result["tool_call_count"] == 6
        assert [c["name"] for c in gateway.calls] == ["file_read"] * 4 + ["vue_patch_validate", "file_modify", "file_modify"]
        assert [c["path"] for c in gateway.calls[4]["arguments"]["candidates"]] == FILES[:2]
        assert gateway.sources == {p: c.replace("old", "new", 1) if p in FILES[:2] else c for p, c in baseline.items()}
    else:
        with pytest.raises(ValueError, match="^VUE_REPAIR_PLAN_INVALID:"):
            await graph.ainvoke(managed_input())
        assert len(gateway.calls) == 4 and gateway.sources == baseline

    assert [c[1]["repairPatch"]["stage"] for c in model.calls] == ["select"] + ["patch"] * (2 if corrects else 3)
    feedback = model.calls[2][1]["repairPatch"]["feedback"]
    assert "只读依赖" in feedback and "完整" in feedback and "patches" in feedback
    assert "select" not in feedback and "readFiles" not in feedback
    assert all(path not in feedback for path in FILES)
    assert caplog.text.count("reason=PATCH_FILES") == (1 if corrects else 3)
    assert all(path not in caplog.text for path in FILES)


@pytest.mark.parametrize("value,reason", [(None, "PATCH_ARRAY_TYPE"), ({}, "PATCH_ARRAY_TYPE"),
                                         ([], "PATCH_ARRAY_EMPTY"), ([{}] * 13, "PATCH_ARRAY_LIMIT")])
def test_patch_array_rejections_are_distinct(value, reason):
    with pytest.raises(ValueError, match=f"^{reason}$"):
        parse_patch_payload({"patches": value}, "patch")


@pytest.mark.parametrize("targets", [[], FILES[:3], [FILES[0]] * 2, [FILES[3]], ["../x"], "src/App.vue"])
def test_scoped_select_rejects_invalid_write_targets(targets):
    with pytest.raises(ValueError, match="^WRITE_TARGETS$"):
        parse_patch_payload({"readFiles": FILES[:2], "writeFiles": targets}, "select", write_targets=[])


async def test_scoped_select_reserves_every_write_before_reading(settings, caplog):
    gateway = ManagedGateway()
    graph, _ = managed_graph(settings, gateway=gateway)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke(managed_input(tool_call_count=settings.vue_max_tool_calls - 3))
    assert not gateway.calls
    assert caplog.text.count("reason=WRITE_TARGET_BUDGET") == 3


@pytest.mark.parametrize("wrong_targets", [FILES[:1], [FILES[0], FILES[2]]])
async def test_scoped_patch_rejects_missing_target_or_write_to_read_dependency(settings, caplog, wrong_targets):
    class WrongTargetsModel(ManagedModel):
        async def repair_patch(self, context):
            turn = await super().repair_patch(context)
            if context["repairPatch"]["stage"] == "patch":
                turn.repair_patch = {"patches": [{"path": path, "old": "old", "new": "new"}
                                                 for path in wrong_targets]}
            return turn

    model, gateway = WrongTargetsModel(read_files=FILES[:3]), ManagedGateway()
    graph, _ = managed_graph(settings, model, gateway)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke(managed_input())
    assert [c["name"] for c in gateway.calls] == ["file_read"] * 3
    assert caplog.text.count("reason=PATCH_TARGET_SCOPE") == 3
    assert all(c["repairPatch"]["writeFiles"] == FILES[:2] for _, c in model.calls[1:])


async def test_old_managed_state_without_write_targets_preserves_original_contract(settings, monkeypatch):
    from ai_service.orchestration.subgraphs import vue

    init = vue.initial_managed_patch

    def restore_legacy_shape(work, sizes):
        state = init(work, sizes)
        del state["write_files"]
        return state

    monkeypatch.setattr(vue, "initial_managed_patch", restore_legacy_shape)
    model, gateway = ManagedModel(), ManagedGateway()
    graph, _ = managed_graph(settings, model, gateway)
    result = await graph.ainvoke(managed_input())
    assert result["tool_call_count"] == 4
    assert all("writeFiles" not in context["repairPatch"] for _, context in model.calls)
    assert [c["name"] for c in gateway.calls] == ["file_read", "file_read", "vue_patch_validate", "file_modify", "file_modify"]
