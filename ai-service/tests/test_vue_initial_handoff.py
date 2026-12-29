"""首次生成可见重读与预算预留交验；补读不是无效重读，交验不是质量成功。"""

from copy import deepcopy

import pytest

from ai_service.models.vue_context import file_content_fingerprint
from ai_service.orchestration.vue_initial_handoff import (
    initial_handoff_ready, initial_reserve_ready, record_initial_result,
)


def state():
    return {"repair_count": 0, "vue_loop": {
        "initial_handoff_enabled": True, "initial_confirmed_files": ["src/App.vue"],
        "initial_visible_repeats": 0, "successful_write": True,
        "file_plan": ["src/App.vue"], "image_used": True,
        "pending_tools": [{"name": "file_read"}], "tool_cursor": 1,
        "visible_files": {"src/app.vue": file_content_fingerprint("full")},
    }}


def read(content="full", **extra):
    return {"tool": "file_read", "arguments": {"relativeFilePath": "src/App.vue"},
            "result": {"content": content, **extra}}


def test_four_visible_unchanged_reads_handoff_without_mutating_input():
    s = state()
    original = deepcopy(s)
    for _ in range(3):
        s["vue_loop"] = record_initial_result(s["vue_loop"], read())
        assert not initial_handoff_ready(s, max_repairs=3)
    s["vue_loop"] = record_initial_result(s["vue_loop"], read())
    assert initial_handoff_ready(s, max_repairs=3)
    assert original["vue_loop"]["initial_visible_repeats"] == 0


def test_initial_private_streak_and_safe_diagnostics_use_same_file_identity():
    from ai_service.orchestration.vue_read_stall import record_visible_read
    loop = state()["vue_loop"]
    history = []
    for _ in range(4):
        item = read()
        loop = record_visible_read(loop, item, history)
        loop = record_initial_result(loop, item)
        history.append(item)
    assert loop["initial_visible_repeats"] == loop["visible_repeat_total"] == 4
    assert loop["omitted_reread_count"] == 0


@pytest.mark.parametrize("case", ["unknown_visibility", "changed", "truncated", "failed", "unknown", "nonread"])
def test_new_information_unknown_and_nonread_reset_visible_streak(case):
    loop = state()["vue_loop"]
    loop["initial_visible_repeats"] = 3
    item = read()
    if case == "unknown_visibility": loop["visible_files"] = {}
    if case == "changed": item = read("new")
    if case == "truncated": item = read(truncated=True)
    if case == "failed": item = read(ok=False)
    if case == "unknown": item["result"] = {"ok": True}
    if case == "nonread": item["tool"] = "dir_read"
    assert record_initial_result(loop, item)["initial_visible_repeats"] == 0


@pytest.mark.parametrize("case", ["disabled", "old_checkpoint", "unwritten", "empty_plan", "pending_file", "image", "partial_batch", "mixed_batch", "missing_round", "invalid_round", "last_round"])
def test_ineligible_state_never_yields(case):
    s = state()
    loop = s["vue_loop"]
    loop["initial_visible_repeats"] = 4
    if case == "disabled": loop["initial_handoff_enabled"] = False
    if case == "old_checkpoint": loop.pop("initial_handoff_enabled")
    if case == "unwritten": loop["successful_write"] = False
    if case == "empty_plan": loop["file_plan"] = []
    if case == "pending_file": loop["file_plan"].append("src/Other.vue")
    if case == "image": loop["image_used"] = False
    if case == "partial_batch": loop["tool_cursor"] = 0
    if case == "mixed_batch": loop["pending_tools"].append({"name": "file_write"}); loop["tool_cursor"] = 2
    if case == "missing_round": s.pop("repair_count")
    if case == "invalid_round": s["repair_count"] = True
    if case == "last_round": s["repair_count"] = 3
    assert not initial_handoff_ready(s, max_repairs=3)
    if case != "mixed_batch":
        s["tool_call_count"] = 48
        assert not initial_reserve_ready(s, max_tools=60, max_repairs=3)


@pytest.mark.parametrize("tool,ok", [("file_modify", False), ("file_write", None), ("file_delete", True)])
def test_later_alias_mutation_invalidates_confirmed_plan_and_same_batch_visibility(tool, ok):
    loop = state()["vue_loop"]
    item = {"tool": tool, "arguments": {"relativeFilePath": "SRC/./App.vue."}, "result": {"ok": ok}}
    result = record_initial_result(loop, item)
    assert not result["initial_confirmed_files"]
    assert not result["visible_files"]
    assert not result["initial_visible_repeats"]
    assert not initial_reserve_ready({**state(), "tool_call_count": 48, "vue_loop": result},
                                     max_tools=60, max_repairs=3)


@pytest.mark.parametrize("ok", [True, False, None, 1, "true"])
def test_only_explicit_success_adds_plan_confirmation(ok):
    loop = state()["vue_loop"]
    loop["initial_confirmed_files"] = []
    item = {"tool": "file_write", "arguments": {"relativeFilePath": "src/App.vue"}, "result": {"ok": ok}}
    assert bool(record_initial_result(loop, item)["initial_confirmed_files"]) is (ok is True)


@pytest.mark.parametrize("used,expected", [(47, False), (48, True), (49, True), (59, True),
                                           (60, False), (61, False), (None, False), (True, False)])
def test_initial_reserve_applies_to_completed_write_batch_only_with_remaining_budget(used, expected):
    # 资格较晚满足时也保留余量，但不会补发工具或把 0 当成有预留。
    s = {**state(), "tool_call_count": used}
    s["vue_loop"]["pending_tools"] = [{"name": "file_write"}]
    assert initial_reserve_ready(s, max_tools=60, max_repairs=3) is expected


class Imports:
    # 集成夹具用真实最终投影构造可见性，不能给所有历史文件伪造已见标记。
    from ai_service.models.base import ModelTurn, ToolCall
    from conftest import FakeModel, FakeToolGateway


class VisibleReadingModel(Imports.FakeModel):
    async def generate(self, branch, context):
        from ai_service.models.vue_context import project_vue_context, initial_visible_file_fingerprints
        self.calls.append(("generate", deepcopy(context)))
        files = ["src/App.vue", "src/Card.vue"]
        if not context["toolResults"]:
            return Imports.ModelTurn("写入", file_plan=files, tool_calls=[
                Imports.ToolCall("file_write", {"relativeFilePath": path, "content": "full"}) for path in files])
        visible = initial_visible_file_fingerprints(project_vue_context(context, fits=lambda _: True))
        return Imports.ModelTurn("核对", vue_visible_files=visible, tool_calls=[
            Imports.ToolCall("file_read", {"relativeFilePath": path}) for path in files])


class CompleteGateway(Imports.FakeToolGateway):
    async def invoke(self, name, arguments, **kwargs):
        result = await super().invoke(name, arguments, **kwargs)
        if name == "file_read": return {"content": "full"}
        if name in {"file_write", "file_modify"}: return {"ok": True}
        return result


@pytest.mark.parametrize("resume", [False, True])
async def test_complete_batches_and_private_checkpoint_yield_after_four_visible_reads(settings, resume, caplog):
    import logging
    from ai_service.orchestration.events import EventEmitter
    from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
    from conftest import MemoryCheckpoint
    from test_subgraphs import CleaningGraphCheckpoint
    from test_vue_subgraph import initial, make_workflow
    model, gateway = VisibleReadingModel(), CompleteGateway()
    checkpoint = CleaningGraphCheckpoint() if resume else MemoryCheckpoint()
    workflow = make_workflow(settings, model, checkpoint, gateway)
    emitter = EventEmitter("subgraph-test")
    graph = build_vue_tool_subgraph(workflow, emitter, "42:subgraph-test", {},
                                   interrupt_after=["execute_tool"] if resume else None)
    config = {"configurable": {"thread_id": "42:subgraph-test"}, "recursion_limit": 300}
    inputs = {**initial(), "context": {"currentArtifact": {"exists": False}}}
    with caplog.at_level(logging.INFO):
        if resume:
            graph.checkpointer = checkpoint.saver
            await graph.ainvoke(inputs, config)
            for _ in range(5):
                saved = await graph.aget_state(config)
                if saved.values["vue_loop"]["initial_visible_repeats"] == 3:
                    break
                await graph.ainvoke(None, config)
            else: pytest.fail("未在读取批次中断点")
            assert saved.values["vue_loop"]["tool_cursor"] == 1
            graph = build_vue_tool_subgraph(workflow, emitter, "42:subgraph-test", {})
            graph.checkpointer = checkpoint.saver
            result = await graph.ainvoke(None, config)
        else:
            result = await graph.ainvoke(inputs, config)
    assert result["tool_call_count"] == 6 and len(gateway.calls) == 6
    assert [call["name"] for call in gateway.calls] == ["file_write"] * 2 + ["file_read"] * 4
    assert "reason=INITIAL_VISIBLE_READ_LIMIT" in caplog.text
    assert "vue_loop" not in result and "initial_handoff" not in str(result["context"])
    assert all("initial_handoff" not in str(context) for _, context in model.calls)
    assert all("initial_confirmed" not in str(event.model_dump()) for event in emitter.events)


async def test_parent_still_runs_build_and_reviewer_after_initial_handoff(settings):
    from conftest import MemoryCheckpoint
    from test_subgraphs import request_for
    from test_vue_subgraph import make_workflow
    model, gateway = VisibleReadingModel(), CompleteGateway()
    events = await make_workflow(settings, model, MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    assert events[-1].type == "completed"
    assert sum(event.type in {"completed", "failed"} for event in events) == 1
    assert any(call["name"] == "project_build" for call in gateway.calls)
    assert any(name == "review" for name, _ in model.calls)


async def test_real_adapter_only_marks_sources_present_in_final_budget_projection_visible():
    import json
    from test_openai_compatible import model_with_response
    from test_vue_dependency_context import context_with, sources_for
    model = model_with_response('{"content":"核对","toolCalls":[]}')
    sources = sources_for([(f"src/data{i}.js", "x" * 11000) for i in range(4)])
    turn = await model.generate("VUE_PROJECT", context_with(sources))
    payload = json.loads(model._client.messages[1].content)
    evidence = payload["vueDependencyContext"]
    assert evidence["omittedFiles"] and evidence["files"]
    assert set(turn.vue_visible_files) == {item["path"].casefold() for item in evidence["files"]}
    assert not set(evidence["omittedFiles"]) & set(turn.vue_visible_files)


class OmittedReadingModel(VisibleReadingModel):
    def __init__(self, *, odd=False, reviews=None):
        super().__init__(reviews=reviews)
        self.odd = odd

    async def generate(self, branch, context):
        if not context['toolResults']:
            return await super().generate(branch, context)
        self.calls.append(('generate', deepcopy(context)))
        # 固定模型不断补读，最终消息没有提供这些文件的完整可见性。
        count = len(context['toolResults'])
        offset = count % 3
        files = ['src/App.vue', 'src/Card.vue', 'src/data.js']
        paths = [files[offset]] if self.odd and count == 2 else [files[offset], files[(offset + 1) % 3]]
        calls = [Imports.ToolCall('file_read', {'relativeFilePath': path}) for path in paths]
        if self.odd and count == 47:
            # 跨阈值批次的第二项是写入，恢复后也不能因先触线而丢掉它。
            calls[1] = Imports.ToolCall('file_write', {'relativeFilePath': 'src/App.vue', 'content': 'updated'})
        return Imports.ModelTurn('补读', tool_calls=calls)


@pytest.mark.parametrize('odd_resume,expected_tools', [(False, 48), (True, 49)])
async def test_initial_reserve_hands_off_omitted_rereads_only_after_whole_batch(settings, odd_resume, expected_tools, caplog):
    import logging
    from ai_service.orchestration.events import EventEmitter
    from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
    from conftest import MemoryCheckpoint
    from test_subgraphs import CleaningGraphCheckpoint
    from test_vue_subgraph import initial, make_workflow

    settings = settings.model_copy(update={'vue_max_tool_calls': 60, 'max_repair_attempts': 3})
    model, gateway = OmittedReadingModel(odd=odd_resume), CompleteGateway()
    checkpoint = CleaningGraphCheckpoint() if odd_resume else MemoryCheckpoint()
    workflow = make_workflow(settings, model, checkpoint, gateway)
    emitter = EventEmitter('subgraph-test')
    graph = build_vue_tool_subgraph(workflow, emitter, '42:subgraph-test', {},
                                   interrupt_after=['execute_tool'] if odd_resume else None)
    config = {'configurable': {'thread_id': '42:subgraph-test'}, 'recursion_limit': 300}
    inputs = {**initial(), 'context': {'currentArtifact': {'exists': False}}}
    with caplog.at_level(logging.INFO):
        if odd_resume:
            graph.checkpointer = checkpoint.saver
            await graph.ainvoke(inputs, config)
            for _ in range(48):
                saved = await graph.aget_state(config)
                if saved.values['tool_call_count'] == 48:
                    break
                await graph.ainvoke(None, config)
            else:
                pytest.fail('未在跨过预留阈值的半批中断')
            assert saved.values['vue_loop']['tool_cursor'] == 1
            assert len(saved.values['vue_loop']['pending_tools']) == 2
            assert len(gateway.calls) == 48
            assert 'reason=INITIAL_NEXT_REPAIR_RESERVE' not in caplog.text
            graph = build_vue_tool_subgraph(workflow, emitter, '42:subgraph-test', {})
            graph.checkpointer = checkpoint.saver
            result = await graph.ainvoke(None, config)
        else:
            result = await graph.ainvoke(inputs, config)
    assert result['tool_call_count'] == expected_tools == len(gateway.calls)
    assert len({call['toolCallId'] for call in gateway.calls}) == expected_tools
    if odd_resume:
        assert gateway.calls[-1]['name'] == 'file_write'
        assert gateway.calls[-1]['arguments']['content'] == 'updated'
    assert 'reason=INITIAL_NEXT_REPAIR_RESERVE' in caplog.text
    assert 'reason=INITIAL_VISIBLE_READ_LIMIT' not in caplog.text
    assert 'vue_loop' not in result
    assert len(model.calls[-1][1]['toolResults']) == expected_tools - 2


async def test_initial_reserve_still_builds_reviews_and_runs_formal_repair(settings):
    from conftest import ChangingSnapshotGateway, MemoryCheckpoint
    from test_subgraphs import request_for
    from test_vue_subgraph import make_workflow

    class UpdatedGateway(CompleteGateway, ChangingSnapshotGateway):
        # 第二轮构建后验证新候选，不能用固定快照伪造正式修复有效。
        pass

    class RepairingModel(OmittedReadingModel):
        async def repair(self, artifact, context):
            self.calls.append(("repair", deepcopy(context)))
            assert len(context["toolResults"]) == 48
            return Imports.ModelTurn("定向修补", tool_calls=[
                Imports.ToolCall("file_write", {"relativeFilePath": "src/App.vue", "content": "repaired"})])

    settings = settings.model_copy(update={"vue_max_tool_calls": 60, "max_repair_attempts": 3})
    model, gateway = RepairingModel(reviews=[False, True]), UpdatedGateway()
    events = await make_workflow(settings, model, MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    assert [event.type for event in events if event.type in {"completed", "failed"}] == ["completed"]
    # 正式修复写一次后剩 11 次，已有正式修复预留随即触发；不再调用第二次修复模型。
    assert [name for name, _ in model.calls if name in {"review", "repair"}] == ["review", "repair", "review"]
    tool_names = [call["name"] for call in gateway.calls]
    assert tool_names.count("file_read") == 46 and tool_names.count("file_write") == 3
    first_build = tool_names.index("project_build")
    assert max(i for i, name in enumerate(tool_names) if name == "file_read") < first_build
    assert first_build < max(i for i, name in enumerate(tool_names) if name == "file_write")
    assert tool_names.count("project_build") == 2


async def test_cancel_at_initial_reserve_boundary_does_not_start_verification(settings):
    from ai_service.orchestration.cancellation import CancellationRegistry
    from conftest import MemoryCheckpoint
    from test_subgraphs import request_for
    from test_vue_subgraph import make_workflow

    cancellations = CancellationRegistry()

    class CancelOnThreshold(CompleteGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if sum(call["name"] in {"file_read", "file_write"} for call in self.calls) == 48:
                cancellations.cancel("42:subgraph-test")
            return result

    settings = settings.model_copy(update={"vue_max_tool_calls": 60, "max_repair_attempts": 3})
    gateway = CancelOnThreshold()
    events = await make_workflow(settings, OmittedReadingModel(), MemoryCheckpoint(), gateway, cancellations).run(
        request_for("VUE_PROJECT"))
    assert events[-1].error.code == "cancelled"
    assert not any(call["name"] == "project_build" for call in gateway.calls)
    assert all(event.type != "completed" for event in events)


@pytest.mark.parametrize("enabled", [False, True])
async def test_optional_initial_history_guard_requires_twelve_full_repeats(settings, enabled, caplog):
    import logging
    from conftest import MemoryCheckpoint
    from test_subgraphs import request_for
    from test_vue_subgraph import make_workflow

    model, gateway = OmittedReadingModel(), CompleteGateway()
    settings = settings.model_copy(update={"vue_initial_history_guard": enabled, "vue_max_tool_calls": 60})
    with caplog.at_level(logging.INFO):
        events = await make_workflow(settings, model, MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    # 两次写入、三次新读、十二次历史重复，触线后仍执行同批第二次读取。
    assert sum(call["name"] == "file_read" for call in gateway.calls) == (16 if enabled else 46)
    assert ("reason=INITIAL_HISTORY_READ_LIMIT" in caplog.text) is enabled
    assert events[-1].type == "completed"
    assert any(call["name"] == "project_build" for call in gateway.calls)
    assert any(name == "review" for name, _ in model.calls)


@pytest.mark.parametrize("case", [
    "ready", "eleven", "changed", "truncated", "write", "phase", "pending", "mixed", "last", "image", "partial",
])
def test_initial_history_guard_only_after_complete_eligible_batch(case):
    from ai_service.orchestration.vue_initial_handoff import initial_history_ready

    s = state()
    loop = s["vue_loop"]
    loop["call_id_prefix"] = "initial"
    history = [{**read(), "toolCallId": f"initial:{i}"} for i in range(13)]
    s["vue_tool_results"] = history
    if case == "eleven":
        history.pop()
    if case == "changed":
        history[-1]["result"]["content"] = "new"
    if case == "truncated":
        history[-1]["result"]["truncated"] = True
    if case == "write":
        history[-2]["tool"] = "file_modify"
    if case == "phase":
        history[0]["toolCallId"] = "other:0"
    if case == "pending":
        loop["file_plan"].append("src/Other.vue")
    if case == "mixed":
        loop["pending_tools"].append({"name": "file_write"})
        loop["tool_cursor"] = 2
    if case == "last":
        s["repair_count"] = 3
    if case == "image":
        loop["image_used"] = False
    if case == "partial":
        loop["tool_cursor"] = 0
    assert initial_history_ready(s, max_repairs=3) is (case == "ready")
