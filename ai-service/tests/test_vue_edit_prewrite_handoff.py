"""已有Vue修改零写入循环的交验回放，不将子图finish当作质量通过。"""

from copy import deepcopy
import logging

import pytest

from ai_service.models.base import ModelTurn, ToolCall
from ai_service.models.vue_context import project_vue_context, visible_file_fingerprints
from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.vue_edit_prewrite import MODIFY_READ_FEEDBACK
from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph, vue_recursion_limit
from ai_service.orchestration.vue_tool_loop import create_vue_loop_nodes
from conftest import FakeModel, MemoryCheckpoint
from test_subgraphs import CleaningGraphCheckpoint, request_for
from test_vue_repair_budget_yield import BuildGateway, ready_state
from test_vue_subgraph import initial, make_workflow


class RepeatingEdit(FakeModel):
    def __init__(self, *, correct=False, visible=True):
        super().__init__()
        self.correct, self.visible = correct, visible

    async def generate(self, branch, context):
        self.calls.append(("generate", deepcopy(context)))
        if self.correct and context["vueGeneration"]["writtenFiles"]:
            return ModelTurn("交回验证")
        if self.correct and context.get("modifyReadFeedback"):
            return ModelTurn("修复当前接线", tool_calls=[ToolCall("file_write", {
                "relativeFilePath": "src/App.vue", "content": "有效修改",
            })])
        visible = visible_file_fingerprints(project_vue_context(context, fits=lambda _: True)) if self.visible else None
        return ModelTurn("核对依赖", vue_visible_files=visible, tool_calls=[
            ToolCall("file_read", {"relativeFilePath": path})
            for path in ("src/App.vue", "src/Card.vue")
        ])


async def run_edit(settings, model, *, legacy=False, exists=True, checkpoint=None, interrupt_after=None):
    gateway = BuildGateway()
    graph = build_vue_tool_subgraph(make_workflow(settings, model, checkpoint or MemoryCheckpoint(), gateway),
                                   EventEmitter("subgraph-test"), "42:subgraph-test", {}, legacy=legacy,
                                   interrupt_after=interrupt_after)
    result = await graph.ainvoke({**initial(), "context": {"currentArtifact": {"exists": exists}}},
                                {"recursion_limit": vue_recursion_limit(settings)})
    return result, gateway


@pytest.mark.parametrize("correct,expected", [(True, 7), (False, 10)])
async def test_visible_repeats_warn_then_write_or_handoff(settings, correct, expected, caplog):
    model = RepeatingEdit(correct=correct)
    with caplog.at_level(logging.INFO):
        result, gateway = await run_edit(settings, model)
    assert result["tool_call_count"] == expected
    assert caplog.text.count("reason=MODIFY_PREWRITE_READ_WARNING") == 1
    assert ("reason=MODIFY_PREWRITE_READ_LIMIT" in caplog.text) is (not correct)
    assert {c["modifyReadFeedback"] for _, c in model.calls if "modifyReadFeedback" in c} == {MODIFY_READ_FEEDBACK}
    assert "modifyReadFeedback" not in result["context"]
    assert "vue_loop" not in result
    assert not any(c["name"] in {"project_build", "vue_source_snapshot"} for c in gateway.calls)
    assert all("modify_prewrite_warning" not in str(c) for _, c in model.calls)
    assert "src/" not in caplog.text and "有效修改" not in caplog.text


async def test_unknown_visibility_still_reserves_tools_in_full_sixty_tool_graph(settings, caplog):
    cfg = settings.model_copy(update={"vue_max_tool_calls": 60, "max_repair_attempts": 3})
    with caplog.at_level(logging.INFO):
        result, gateway = await run_edit(cfg, RepeatingEdit(visible=False))
    assert result["tool_call_count"] == 48
    assert len(gateway.calls) == 48
    assert "reason=MODIFY_PREWRITE_RESERVE" in caplog.text
    assert "reason=MODIFY_PREWRITE_READ_WARNING" not in caplog.text


@pytest.mark.parametrize("case", [
    "missing_baseline", "false_baseline", "numeric_baseline", "string_baseline", "written",
    "historical_write", "missing_count", "invalid_count", "last_repair", "no_repairs",
    "pending_image", "pending_file", "partial_batch", "mixed", "truncated", "failed", "unknown", "disabled",
])
async def test_ineligible_batches_never_handoff_before_write(settings, case):
    state = ready_state()
    state.update(repair_count=0, tool_call_count=28, context={"currentArtifact": {"exists": True}})
    loop = state["vue_loop"]
    loop["successful_write"] = False
    if case == "missing_baseline":
        state["context"] = {}
    if case in {"false_baseline", "numeric_baseline", "string_baseline"}:
        state["context"]["currentArtifact"]["exists"] = {"false_baseline": False, "numeric_baseline": 1,
                                                          "string_baseline": "true"}[case]
    if case == "written":
        loop["successful_write"] = True
        state["tool_call_count"] = 20
        loop["read_only_batches"] = 0
    if case == "historical_write":
        state["vue_tool_results"].insert(0, {"toolCallId": loop["call_id_prefix"] + ":1",
                                             "tool": "file_write", "result": {"ok": True}})
    if case == "missing_count":
        state.pop("repair_count")
    if case == "invalid_count":
        state["repair_count"] = True
    if case == "last_repair":
        state["repair_count"] = settings.max_repair_attempts
    if case == "no_repairs":
        settings = settings.model_copy(update={"max_repair_attempts": 0})
    if case == "pending_image":
        loop["image_used"] = False
    if case == "pending_file":
        loop["file_plan"] = ["src/Pending.vue"]
    if case == "partial_batch":
        loop["pending_tools"].append({"name": "file_read"})
    if case == "mixed":
        loop["pending_tools"][0]["name"] = "dir_read"
    if case in {"truncated", "failed", "unknown"}:
        state["vue_tool_results"][-1]["result"] = {
            "truncated": {"content": "部分", "truncated": True}, "failed": {"content": "失败", "ok": False},
            "unknown": {"ok": True},
        }[case]
    before = deepcopy(state)
    nodes = create_vue_loop_nodes(make_workflow(settings, FakeModel(), MemoryCheckpoint()),
                                  EventEmitter("subgraph-test"), "42:subgraph-test", "vue_agent",
                                  modify_budget_guard=case != "disabled")
    result = await nodes["continue_loop"](state)
    assert result["vue_loop"]["next_step"] == ("execute_tool" if case == "partial_batch" else "model_turn")
    assert state == before


async def test_reserve_does_not_drop_second_read(settings):
    state = ready_state()
    state.update(repair_count=0, tool_call_count=28, context={"currentArtifact": {"exists": True}})
    loop = state["vue_loop"]
    loop["successful_write"] = False
    loop["pending_tools"].append({"name": "file_read", "arguments": {"relativeFilePath": "src/Other.vue"}})
    gateway = BuildGateway()
    nodes = create_vue_loop_nodes(make_workflow(settings, FakeModel(), MemoryCheckpoint(), gateway),
                                  EventEmitter("subgraph-test"), "42:subgraph-test", "vue_agent",
                                  modify_budget_guard=True)
    state.update(await nodes["continue_loop"](state))
    assert state["vue_loop"]["next_step"] == "execute_tool"
    state.update(await nodes["execute_tool"](state))
    result = await nodes["continue_loop"](state)
    assert result["vue_loop"]["next_step"] == "finish"
    assert state["tool_call_count"] == 29
    assert len(gateway.calls) == 1


async def test_warning_survives_graph_rebuild(settings):
    checkpoint, model, gateway = CleaningGraphCheckpoint(), RepeatingEdit(), BuildGateway()
    workflow = make_workflow(settings, model, checkpoint, gateway)
    graph = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {},
                                   interrupt_after=["continue_loop"])
    graph.checkpointer = checkpoint.saver
    config = {"configurable": {"thread_id": "42:subgraph-test"}, "recursion_limit": 300}
    await graph.ainvoke({**initial(), "context": {"currentArtifact": {"exists": True}}}, config)
    for _ in range(10):
        saved = await graph.aget_state(config)
        if saved.values["vue_loop"].get("modify_prewrite_warning"):
            break
        await graph.ainvoke(None, config)
    else:
        pytest.fail("未在有限读取内纠偏")
    assert saved.values["tool_call_count"] == 6
    rebuilt = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {})
    rebuilt.checkpointer = checkpoint.saver
    result = await rebuilt.ainvoke(None, config)
    assert result["tool_call_count"] == 10


async def test_handoff_runs_build_repair_and_review_in_parent_graph(settings):
    class Model(RepeatingEdit):
        async def repair(self, artifact, context):
            if not any(":vue-repair:" in r["toolCallId"] for r in context["toolResults"]):
                return ModelTurn("修复组件", tool_calls=[ToolCall("file_write", {
                    "relativeFilePath": "src/App.vue", "content": "修复后的组件",
                })])
            return ModelTurn("交回构建")

    model, gateway = Model(), BuildGateway()
    gateway.artifact_context = {"exists": True}
    events = await make_workflow(settings, model, MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    assert events[-1].type == "completed"
    assert sum(e.type in {"completed", "failed"} for e in events) == 1
    assert sum(c["name"] == "project_build" for c in gateway.calls) == 2
    assert sum(n == "review" for n, _ in model.calls) == 1
    assert sum(c["name"] == "file_write" for c in gateway.calls) == 1
    assert all("modifyReadFeedback" not in c["context"] for n, c in model.calls if n == "review")


@pytest.mark.parametrize("consecutive,total,warned,warning_total,expected", [
    (4, 4, False, 0, "warn"), (3, 8, False, 0, None),
    (0, 8, True, 4, None), (3, 8, True, 4, None),
    (4, 7, True, 4, None), (4, 8, True, 4, "repeat"),
])
def test_new_information_interrupts_visible_repeat_handoff(consecutive, total, warned, warning_total, expected):
    from ai_service.orchestration.vue_edit_prewrite import existing_edit_prewrite_action
    state = ready_state()
    state.update(repair_count=0, tool_call_count=6, context={"currentArtifact": {"exists": True}})
    loop = state["vue_loop"]
    loop.update(successful_write=False, visible_repeat_count=consecutive, visible_repeat_total=total,
                modify_prewrite_warning=warned, modify_prewrite_warning_visible_total=warning_total)
    assert existing_edit_prewrite_action(state, loop, enabled=True, max_tools=60, max_repairs=3) == expected


@pytest.mark.parametrize("legacy,exists", [(True, True), (False, False), (False, None), (False, 1)])
async def test_first_generation_and_legacy_still_use_original_budget(settings, legacy, exists):
    with pytest.raises(ValueError, match="VUE_TOOL_CALL_LIMIT_EXCEEDED"):
        await run_edit(settings, RepeatingEdit(), legacy=legacy, exists=exists)


async def test_old_progress_without_new_fields_reserves_and_cancellation_precedes_it(settings):
    from ai_service.orchestration.cancellation import GenerationCancelled
    state = ready_state()
    state.update(repair_count=0, tool_call_count=28, context={"currentArtifact": {"exists": True}})
    loop = state["vue_loop"]
    loop["successful_write"] = False
    loop.pop("modify_prewrite_warning", None)
    loop.pop("modify_prewrite_warning_visible_total", None)
    workflow = make_workflow(settings, FakeModel(), MemoryCheckpoint())
    nodes = create_vue_loop_nodes(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", "vue_agent",
                                  modify_budget_guard=True)
    result = await nodes["continue_loop"](state)
    assert result["vue_loop"]["next_step"] == "finish"
    workflow.cancellations.cancel("42:subgraph-test")
    with pytest.raises(GenerationCancelled):
        await nodes["continue_loop"](state)


@pytest.mark.parametrize(("prompt", "target", "reads"), [
    ("检查两个文件", None, 6),
    ("只修改卡片标题", "src/Card.vue", 4),
    ("只修改卡片标题（src/Card.vue）", "src/Card.vue", 4),
    ("只修改首页标题", "src/App.vue", 5),
    ("只修改首页标题（src/App.vue）", "src/App.vue", 5),
])
async def test_alternating_budget_omissions_warn_then_write_or_handoff(settings, caplog, prompt, target, reads):
    # 两份源码经双层转义后合计超过 32 KiB，仍须覆盖省略纠偏及交验。
    class LargeReadGateway(BuildGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if name == "file_read":
                return {"content": arguments["relativeFilePath"] + "x" * 9000 + '"' * 2100}
            return result

    class AlternatingEdit(FakeModel):
        async def generate(self, branch, context):
            projected = project_vue_context(context, fits=lambda _: True)
            assert "_modifyLatestBatchSize" not in projected
            visible = visible_file_fingerprints(projected)
            self.calls.append((visible, context.get("modifyReadFeedback")))
            if context["vueGeneration"]["writtenFiles"]:
                return ModelTurn("交验")
            # 目标由夹具指定。提醒时只有卡片可见，若要改首页必须先补读，不能猜写。
            assert context["prompt"] == prompt
            if target in visible and context.get("modifyReadFeedback"):
                return ModelTurn("修改标题", tool_calls=[ToolCall("file_modify", {
                    "relativeFilePath": target, "oldContent": target, "newContent": "新标题",
                })])
            path = "src/Card.vue" if "src/App.vue" in visible else "src/App.vue"
            return ModelTurn("读取另一文件", vue_visible_files=visible, tool_calls=[
                ToolCall("file_read", {"relativeFilePath": path}),
            ])

    cfg = settings.model_copy(update={"vue_max_tool_calls": 60, "max_repair_attempts": 3})
    gateway, model = LargeReadGateway(), AlternatingEdit()
    graph = build_vue_tool_subgraph(make_workflow(cfg, model, MemoryCheckpoint(), gateway),
                                   EventEmitter("subgraph-test"), "42:subgraph-test", {})
    with caplog.at_level(logging.INFO):
        result = await graph.ainvoke({**initial(), "context": {"currentArtifact": {"exists": True}, "prompt": prompt}},
                                    {"recursion_limit": vue_recursion_limit(cfg)})
    assert all(feedback is None for _, feedback in model.calls[:4])
    assert model.calls[4][1] == MODIFY_READ_FEEDBACK
    assert caplog.text.count("reason=MODIFY_PREWRITE_OMITTED_WARNING") == 1
    assert "modifyReadFeedback" not in result["context"] and "vue_loop" not in result
    assert set(model.calls[4][0]) == {"src/Card.vue"}
    assert [c["arguments"]["relativeFilePath"] for c in gateway.calls[:reads]] == (
        ["src/App.vue", "src/Card.vue"] * 3
    )[:reads]
    if target:
        assert set(model.calls[reads][0]) == {target}
        assert result["tool_call_count"] == reads + 1
        assert [c["name"] for c in gateway.calls] == ["file_read"] * reads + ["file_modify"]
        assert gateway.calls[-1]["arguments"]["relativeFilePath"] == target
        assert "reason=MODIFY_PREWRITE_OMITTED_LIMIT" not in caplog.text
        assert model.calls[-1][1] is None
        return
    assert result["tool_call_count"] == 6  # 两次新读取，两次补读触发警告，再两次交验。
    assert [c["name"] for c in gateway.calls] == ["file_read"] * 6
    assert len(result["context"]["toolResults"]) == 6
    assert "modifyReadFeedback" not in result["context"]
    assert [len(visible) for visible, _ in model.calls] == [0, 1, 1, 1, 1, 1]
    assert sum(bool(feedback) for _, feedback in model.calls) == 2
    assert caplog.text.count("reason=MODIFY_PREWRITE_OMITTED_LIMIT") == 1
    assert "reason=MODIFY_PREWRITE_RESERVE" not in caplog.text


@pytest.mark.parametrize("can_fit", [True, False])
def test_existing_edit_compacts_stale_reads_and_preserves_complete_latest_batch(can_fit):
    from ai_service.models.vue_context import HISTORY_MESSAGE_BYTES, _message_bytes
    from test_vue_context import record

    source = "x" * 9000 if can_fit else "x" * 9000 + '"' * 2100
    history = [record(i, source, "src/App.vue") for i in range(1, 21)]
    history.append(record(21, source, "src/Card.vue"))
    context = {"toolResults": history, "_modifyLatestBatchSize": 2}
    before = deepcopy(context)
    projection = project_vue_context(context, fits=lambda _: True)
    assert context == before and "_modifyLatestBatchSize" not in projection
    assert len(projection["toolResults"]) == 2
    assert projection["toolResults"][-1] == history[-1]
    assert _message_bytes(projection["toolResults"]) <= HISTORY_MESSAGE_BYTES
    if can_fit:
        assert projection["toolResults"][0] == history[-2]
    else:
        assert projection["toolResults"][0]["result"].get("contextOmitted") is True
        assert "缩小本次修改的工作集" in projection["toolContextPolicy"]


def test_omitted_heading_hint_is_optional_and_never_counts_as_visible():
    from test_vue_context import record

    padding = "x" * 9000 + '"' * 2100
    title = "<template><main><h2>商品详情</h2></main></template>"
    history = [record(1, title + padding, "src/Card.vue"), record(2, padding, "src/App.vue")]
    context = {"prompt": "首页标题沿用卡片标题", "toolResults": history, "_modifyLatestBatchSize": 1}
    original = deepcopy(context)
    projected = project_vue_context(context, fits=lambda _: True)
    assert projected["toolResults"][0]["result"]["staticHeadingHint"] == "商品详情"
    assert set(visible_file_fingerprints(projected)) == {"src/App.vue"}
    assert context == original
    # 实际输入限制导致的省略不等于两份文件超过历史硬上限。
    small = [record(1, title), record(2, "短文本")]
    for source, fits in [
        ({**context, "toolResults": small}, lambda p: "商品详情" not in str(p["toolResults"][0]["result"].get("content", ""))),
        (context, lambda p: "staticHeadingHint" not in str(p)),
        ({"prompt": "修改标题", "toolResults": history}, lambda _: True),
        ({**context, "prompt": "修改背景色"}, lambda _: True),
        ({**context, "toolResults": [history[0], record(3, "", "src/Card.vue", "file_modify"), history[1]]}, lambda _: True),
    ]:
        assert "staticHeadingHint" not in str(project_vue_context(source, fits=fits))


def test_warned_heading_edit_distinguishes_reference_from_write_target():
    from test_vue_context import record

    padding = "中" * 5600
    card = record(1, "<template><h2>商品详情</h2></template>" + padding, "src/Card.vue")
    app = record(2, padding, "src/App.vue")
    context = {"prompt": "首页标题沿用卡片标题", "toolResults": [card, app],
               "_modifyLatestBatchSize": 1, "modifyReadFeedback": MODIFY_READ_FEEDBACK}
    original = deepcopy(context)
    projected = project_vue_context(context, fits=lambda _: True)
    assert "仅作文字来源" in projected["toolContextPolicy"]
    assert projected["toolResults"][0]["result"]["staticHeadingHint"] == "商品详情"
    assert projected["toolResults"][-1] == app
    assert set(visible_file_fingerprints(projected)) == {"src/App.vue"}
    assert context == original

    # 纠偏说明放不下时仍可使用原线索，不能牺牲完整读取。
    normal = project_vue_context({**context, "modifyReadFeedback": None}, fits=lambda _: True)
    fallback = project_vue_context(context, fits=lambda p: "仅作文字来源" not in p["toolContextPolicy"])
    assert fallback["toolContextPolicy"] == normal["toolContextPolicy"]
    assert fallback["toolResults"] == projected["toolResults"]
    assert "仅作文字来源" not in project_vue_context(
        {**context, "toolResults": [app]}, fits=lambda _: True
    )["toolContextPolicy"]


@pytest.mark.parametrize("count", [4, 5])
def test_alternating_heading_evidence_in_final_messages(settings, count):
    import json

    from ai_service.models.openai_compatible import OpenAICompatibleModel
    from test_vue_context import record

    # 四次预读后卡片可见，再补读首页时两者对换，摘要始终不能算作可写全文。
    paths = ["src/App.vue", "src/Card.vue"]
    titles = ["首页", "商品详情"]
    padding = "<!--" + "x" * 9000 + '"' * 2100 + "-->"
    history = [
        record(i, f"<template><h2>{titles[i % 2]}</h2></template>" + padding, paths[i % 2])
        for i in range(count)
    ]
    context = {"prompt": "只把首页标题文字改为与卡片当前标题完全相同的静态文字，保留其他内容。",
               "_modifyLatestBatchSize": 1, "modifyReadFeedback": MODIFY_READ_FEEDBACK, "toolResults": history}
    visible = {}
    model = OpenAICompatibleModel(settings.model_copy(update={"model_api_key": "offline"}))
    messages = model._vue_messages("修改", context, generation=True, visibility=visible)
    payload = json.loads(messages[-1].content)
    assert "仅作文字来源" in payload["toolContextPolicy"]
    summary, full = payload["toolResults"]
    assert summary["arguments"]["relativeFilePath"] == paths[count % 2]
    assert summary["result"]["staticHeadingHint"] == titles[count % 2]
    assert full == history[-1]
    assert set(visible) == {paths[(count - 1) % 2]}
    assert "staticHeadingHint" not in str(context)


@pytest.mark.parametrize("template", [
    """<template><span title='<h1>伪标题</h1>'></span></template>""",
    '<template><div v-if="show"><h2>可选</h2></div></template>',
    "<template><h1>{{title}}</h1></template>",
    "<template><!-- <h1>旧标题</h1> --></template>",
    "<template><h1>甲</h1><h2>乙</h2></template>",
    "<template><h1 v-text='name'>甲</h1></template>",
    "<script>const x = '<template><h1>甲</h1></template>'</script>",
])
def test_ambiguous_heading_is_not_dependency_evidence(template):
    from test_vue_context import record

    large = "x" * 9000 + '"' * 2100
    context = {"prompt": "修改标题", "toolResults": [record(1, template + large), record(2, large)], "_modifyLatestBatchSize": 2}
    assert "staticHeadingHint" not in str(project_vue_context(context, fits=lambda _: True))


def test_heading_hint_cannot_displace_latest_read_at_history_limit():
    from ai_service.models.vue_context import HISTORY_MESSAGE_BYTES, _message_bytes
    from test_vue_context import record

    first = record(1, "<template><h1>测试</h1></template>" + "中" * 5000)
    latest = record(2, "中" * 8000)
    context = {"prompt": "改标题", "toolResults": [first, latest], "_modifyLatestBatchSize": 1}
    plain = project_vue_context({**context, "prompt": ""}, fits=lambda _: True)
    latest["result"]["content"] += "x" * (HISTORY_MESSAGE_BYTES - _message_bytes(plain["toolResults"]))
    result = project_vue_context(context, fits=lambda _: True)
    assert _message_bytes(result["toolResults"]) == HISTORY_MESSAGE_BYTES
    assert result["toolResults"][-1] == latest
    assert "staticHeadingHint" not in str(result)


@pytest.mark.parametrize("barrier", ["write", "truncated", "changed", "none", "unknown_visibility"])
def test_postwrite_reread_distinguishes_history_from_current_version(barrier, monkeypatch):
    from ai_service.orchestration import vue_read_stall as stall
    from test_vue_context import record

    target = "src/Card.vue"
    text = "标题" * 5000
    current = record(60, text, target)
    history = [record(i, text + str(i), target) for i in range(1, 56)]
    history.append(record(56, text, target))
    if barrier == "write":
        history.append(record(57, "", target, "file_modify"))
    if barrier == "truncated":
        partial = record(57, text, target)
        partial["result"]["truncated"] = True
        history.append(partial)
    if barrier == "changed":
        history.append(record(57, "不同内容", target))
    history.append(record(58, "其他", "src/App.vue"))
    loop = {"modify_batch_context_enabled": True, "modify_visibility_known": barrier != "unknown_visibility",
            "modify_omitted_read_streak": 1, "successful_write": True}
    original = deepcopy(history)
    fingerprints = []
    fingerprint = stall.file_content_fingerprint

    def count_calls(content):
        fingerprints.append(len(content))
        return fingerprint(content)

    monkeypatch.setattr(stall, "file_content_fingerprint", count_calls)
    progress = stall.record_visible_read(loop, current, history)
    assert progress["visible_repeat_total"] == 0
    assert progress["omitted_reread_count"] == 1
    # 曾经读到过该版本不等于最近同路径操作仍能证明它没有变化。
    assert progress["modify_omitted_read_streak"] == (2 if barrier == "none" else 0)
    assert history == original and loop["modify_omitted_read_streak"] == 1
    assert len(fingerprints) <= 1


@pytest.mark.parametrize("same_batch", [False, True])
async def test_postwrite_omitted_second_target_remains_editable(settings, same_batch):
    first, second = "src/App.vue", "src/Card.vue"
    padding = "x" * 9000 + '"' * 2100
    files = {first: "书架" + padding, second: "计划" + padding}

    class Gateway(BuildGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            path = arguments["relativeFilePath"]
            if name == "file_read":
                return {"content": files[path]}
            assert name == "file_modify"
            assert files[path].count(arguments["oldContent"]) == 1
            files[path] = files[path].replace(arguments["oldContent"], arguments["newContent"])
            return result

    def read(path):
        return ToolCall("file_read", {"relativeFilePath": path})

    def change(path, old, new):
        return ToolCall("file_modify", {"relativeFilePath": path, "oldContent": old, "newContent": new})

    class TwoTitles(FakeModel):
        async def generate(self, branch, context):
            visible = visible_file_fingerprints(project_vue_context(context, fits=lambda _: True))
            self.calls.append(visible)
            history = context["toolResults"]
            if not history:
                tools = [read(second), read(first)]
            elif len(history) == 2:
                assert set(visible) == {first}
                tools = [change(first, "书架", "我的书架")]
                if same_batch:
                    tools.append(read(second))
            elif len(history) == 3:
                tools = [read(second)]
            elif len(history) == 4:
                # 第二份源码必须重新可见，不能根据第一份写入回执判定双改完成。
                assert second in visible
                assert set(history[2]["arguments"]) == {"relativeFilePath"}
                tools = [change(second, "计划", "本周阅读")]
            else:
                return ModelTurn("交验")
            return ModelTurn("处理标题", tool_calls=tools, vue_visible_files=visible)

    model, gateway = TwoTitles(), Gateway()
    graph = build_vue_tool_subgraph(make_workflow(settings, model, MemoryCheckpoint(), gateway),
                                   EventEmitter("subgraph-test"), "42:subgraph-test", {})
    result = await graph.ainvoke({**initial(), "context": {
        "currentArtifact": {"exists": True}, "prompt": "修改首页与卡片标题",
    }}, {"recursion_limit": vue_recursion_limit(settings)})
    assert files == {first: "我的书架" + padding, second: "本周阅读" + padding}
    assert result["tool_call_count"] == 5
    assert len(model.calls) == (4 if same_batch else 5)


@pytest.mark.parametrize("legacy,exists,expected", [(False, True, 1), (True, True, 2), (False, False, 2)])
async def test_invalid_edit_json_retries_one_tool_without_executing_discarded_batch(
    settings, legacy, exists, expected,
):
    class InvalidEdit(FakeModel):
        async def generate(self, branch, context):
            self.calls.append(("generate", deepcopy(context)))
            if len(self.calls) == 1:
                return ModelTurn("丢弃", vue_output_invalid=True, tool_calls=[
                    ToolCall("file_read", {"relativeFilePath": "src/Discard.vue"}),
                ])
            if len(self.calls) == 2:
                return ModelTurn("读取", tool_calls=[
                    ToolCall("file_read", {"relativeFilePath": "src/App.vue"}),
                ])
            return ModelTurn("交验")

    model = InvalidEdit()
    result, gateway = await run_edit(settings, model, legacy=legacy, exists=exists)
    turns = [ctx["vueGeneration"] for _, ctx in model.calls]
    assert [turn["maxToolCallsPerTurn"] for turn in turns] == [2, expected, expected]
    assert [turn["retryCount"] for turn in turns] == [0, 0, 0]
    assert [turn["remainingToolCalls"] for turn in turns] == [settings.vue_max_tool_calls - n for n in (0, 0, 1)]
    assert [call["arguments"]["relativeFilePath"] for call in gateway.calls] == ["src/App.vue"]
    assert result["tool_call_count"] == 1
