"""依赖预读不扩大写入范围，末项声明必须回到原构建和审查。"""

from copy import deepcopy
from dataclasses import asdict

import pytest

from ai_service.models.base import ModelTurn, ToolCall
from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
from ai_service.orchestration.vue_repair_workset import (
    initial_repair_work, prepare_work_turn, repair_work_payload, record_work_result,
)
from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
from test_subgraphs import CleaningGraphCheckpoint, request_for
from test_vue_repair_workset import FILES, ISSUES
from test_vue_subgraph import initial, make_workflow


def reads(*paths):
    return asdict(ModelTurn("确认必要依赖", tool_calls=[
        ToolCall("file_read", {"relativeFilePath": path}) for path in paths
    ]))


def test_four_dependencies_can_be_read_before_committing_to_three_write_files():
    work = initial_repair_work(ISSUES[:1], FILES)
    for paths in (FILES[:2], FILES[2:4]):
        work, action = prepare_work_turn(work, reads(*paths))
        assert action == "execute" and not work["active"]
    assert repair_work_payload(work)["preReadRemaining"] == 0
    before = deepcopy(work)
    with pytest.raises(ValueError, match="VUE_REPAIR_WORKSET_STALLED"):
        prepare_work_turn(work, reads(FILES[4]))
    assert work == before
    work, _ = prepare_work_turn(work, asdict(ModelTurn("限定实际修改范围", repair_plan={
        "issueIndex": 0, "files": FILES[:2],
    })))
    assert repair_work_payload(work)["phase"] == "edit"
    assert repair_work_payload(work)["preReadRemaining"] == 0
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        prepare_work_turn(work, reads(FILES[3]))


@pytest.mark.parametrize("bad", [
    ToolCall("file_read", {"relativeFilePath": "../bad"}),
    ToolCall("file_read", {"relativeFilePath": "src/Outside.vue"}),
    ToolCall("file_write", {"relativeFilePath": FILES[0], "content": "bad"}),
    ToolCall("file_modify", {"relativeFilePath": FILES[0], "oldContent": "a", "newContent": "b"}),
    ToolCall("file_delete", {"relativeFilePath": FILES[0]}),
    ToolCall("dir_read", {"relativeDirPath": "src"}),
    ToolCall("image_search", {"query": "无关素材"}),
])
async def test_invalid_preread_batch_never_executes_first_valid_read(settings, bad):
    class Invalid(FakeModel):
        async def repair(self, artifact, context):
            return ModelTurn("失败整批不执行", tool_calls=[
                ToolCall("file_read", {"relativeFilePath": FILES[0]}), bad,
            ])
    gateway = FakeToolGateway()
    graph = build_vue_tool_subgraph(make_workflow(settings, Invalid(), MemoryCheckpoint(), gateway),
        EventEmitter("subgraph-test"), "42:subgraph-test", {}, node="repair")
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await graph.ainvoke({**initial(), "repair_issues": ISSUES[:1], "repair_file_manifest": FILES})
    assert gateway.calls == []


def test_old_checkpoint_does_not_gain_preread_budget():
    work = initial_repair_work(ISSUES[:1], FILES)
    work.pop("pre_read_count", None)
    assert repair_work_payload(work)["preReadRemaining"] == 0
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        prepare_work_turn(work, reads(FILES[0]))


@pytest.mark.parametrize("count", [True, -1, 5, "0", None])
def test_invalid_old_counter_never_grants_reads(count):
    work = initial_repair_work(ISSUES[:1], FILES)
    work["pre_read_count"] = count
    assert repair_work_payload(work)["preReadRemaining"] == 0
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        prepare_work_turn(work, reads(FILES[0]))


def test_duplicate_reads_still_count_and_last_tools_cannot_all_be_reads():
    from ai_service.orchestration.vue_repair_workset import require_write_after_reads, finish_work_batch
    work = initial_repair_work(ISSUES[:1], FILES)
    work, _ = prepare_work_turn(work, reads(FILES[0], FILES[0]))
    assert repair_work_payload(work)["preReadRemaining"] == 2
    work = finish_work_batch(work, [{"tool": "file_read", "result": {"content": "完整"}}])
    assert work["read_batches"] == 0
    with pytest.raises(ValueError, match="VUE_REPAIR_WORKSET_STALLED"):
        require_write_after_reads(work, reads(FILES[1], FILES[2])["tool_calls"], remaining_tools=2)


async def test_preread_cancel_never_executes_and_shared_budget_is_not_reset(settings):
    from ai_service.orchestration.cancellation import GenerationCancelled
    gateway, checkpoint = SourceGateway(), MemoryCheckpoint()
    workflow = make_workflow(settings, PreReader(), checkpoint, gateway)
    workflow.cancellations.cancel("42:subgraph-test")
    graph = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {}, node="repair")
    with pytest.raises(GenerationCancelled):
        await graph.ainvoke({**initial(), "repair_issues": ISSUES[:1], "repair_file_manifest": FILES})
    assert not gateway.calls
    graph = build_vue_tool_subgraph(make_workflow(settings, PreReader(), MemoryCheckpoint(), gateway),
        EventEmitter("subgraph-test"), "42:subgraph-test", {}, node="repair")
    with pytest.raises(ValueError, match="VUE_REPAIR_WORKSET_STALLED"):
        await graph.ainvoke({**initial(), "tool_call_count": settings.vue_max_tool_calls - 2,
            "repair_issues": ISSUES[:1], "repair_file_manifest": FILES})
    assert not gateway.calls


@pytest.mark.parametrize("last", [False, True])
def test_legal_claim_resets_only_next_issue_and_last_claim_finishes(last):
    work = initial_repair_work(ISSUES[:1] if last else ISSUES[:2], FILES)
    work, _ = prepare_work_turn(work, reads(*FILES[:2]))
    work, _ = prepare_work_turn(work, asdict(ModelTurn("计划", repair_plan={"issueIndex": 0, "files": FILES[:1]})))
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        prepare_work_turn(work, asdict(ModelTurn("假完成", completed_issue_index=0)))
    work = record_work_result(work, {"tool": "file_write", "result": {"ok": True}})
    work, action = prepare_work_turn(work, asdict(ModelTurn("该项待验证", completed_issue_index=0)))
    assert action == ("finish" if last else "continue")
    payload = repair_work_payload(work)
    assert payload["phase"] == ("verify" if last else "pre_read")
    assert payload["preReadRemaining"] == (0 if last else 4)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        prepare_work_turn(work, asdict(ModelTurn("重复声明", completed_issue_index=0)))
    assert "pre_read_count" not in str(payload)


class PreReader(FakeModel):
    async def repair(self, artifact, context):
        self.calls.append(("repair", deepcopy(context)))
        work = context["repairWork"]
        if not work["activePlan"]:
            remaining = work.get("preReadRemaining", 4)
            if remaining:
                paths = FILES[4 - remaining:6 - remaining]
                return ModelTurn("确认依赖", tool_calls=[ToolCall("file_read", {"relativeFilePath": p}) for p in paths])
            return ModelTurn("修正调用", repair_plan={"issueIndex": 0, "files": FILES[:1]},
                tool_calls=[ToolCall("file_write", {"relativeFilePath": FILES[0], "content": "已修复"})])
        return ModelTurn("交回可信验证", completed_issue_index=0)


class SourceGateway(FakeToolGateway):
    def __init__(self):
        super().__init__()
        self.sources = {path: "初始内容" for path in FILES}

    async def invoke(self, name, arguments, **kwargs):
        result = await super().invoke(name, arguments, **kwargs)
        if name == "file_read":
            return {"content": self.sources[arguments["relativeFilePath"]]}
        if name == "file_write":
            self.sources[arguments["relativeFilePath"]] = arguments["content"]
            return {"ok": True}
        if name == "vue_source_snapshot":
            return {"files": [{"path": path, "content": content, "truncated": False}
                              for path, content in self.sources.items()], "eligibleFileCount": 6,
                    "includedFileCount": 6, "omittedFileCount": 0, "truncated": False}
        return result


async def test_last_claim_needs_no_extra_model_turn_but_parent_still_builds_reviews(settings):
    from ai_service.models.single_quality_review import SingleReviewResult
    model = PreReader(reviews=[SingleReviewResult(verdict="REPAIR", issues=ISSUES[:1]), True])
    gateway = SourceGateway()
    events = await make_workflow(settings, model, MemoryCheckpoint(), gateway).run(request_for("VUE_PROJECT"))
    assert events[-1].type == "completed"
    assert sum(e.type in {"completed", "failed"} for e in events) == 1
    assert sum(name == "repair" for name, _ in model.calls) == 4
    assert sum(c["name"] == "file_read" for c in gateway.calls) == 4
    assert sum(c["name"] == "project_build" for c in gateway.calls) == 2
    assert sum(name == "review" for name, _ in model.calls) == 2
    assert "pre_read_count" not in str([e.model_dump() for e in events])


async def test_preread_checkpoint_resumes_pending_second_tool_without_reset(settings):
    checkpoint, model, gateway = CleaningGraphCheckpoint(), PreReader(), SourceGateway()
    workflow = make_workflow(settings, model, checkpoint, gateway)
    graph = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {},
        node="repair", interrupt_after=["execute_tool"])
    graph.checkpointer = checkpoint.saver
    config = {"configurable": {"thread_id": "42:subgraph-test"}, "recursion_limit": 300}
    await graph.ainvoke({**initial(), "repair_issues": ISSUES[:1], "repair_file_manifest": FILES}, config)
    saved = await graph.aget_state(config)
    assert saved.values["vue_loop"]["repair_work"]["pre_read_count"] == 2
    assert saved.values["tool_call_count"] == 1
    rebuilt = build_vue_tool_subgraph(workflow, EventEmitter("subgraph-test"), "42:subgraph-test", {}, node="repair")
    rebuilt.checkpointer = checkpoint.saver
    result = await rebuilt.ainvoke(None, config)
    assert result["tool_call_count"] == 5
    calls = [c for c in gateway.calls if c["name"] in {"file_read", "file_write"}]
    assert len(calls) == len({c["toolCallId"] for c in calls}) == 5
    assert "repairWork" not in result["context"]


async def test_accepted_response_clears_stale_feedback_without_resetting_retry_budget(settings):
    from test_vue_plan_rejection_diagnostics import make_nodes
    work = initial_repair_work(ISSUES[:1], FILES)
    _, nodes, state, _ = make_nodes(settings, retries=1, work=work, response=reads(FILES[0]))
    state["context"] = {**state["context"], "repairPlanFeedback": "前一轮拒绝反馈"}
    result = await nodes["validate_turn"](state)
    assert "repairPlanFeedback" not in result["context"]
    assert result["vue_loop"]["format_retries"] == 1
    assert result["vue_loop"]["next_step"] == "execute_tool"


def test_preread_projection_keeps_latest_whole_result_and_original_budget():
    from ai_service.models.vue_context import project_vue_context
    from test_vue_context import record
    work = initial_repair_work(ISSUES[:1], FILES)
    context = {"repairWork": repair_work_payload(work),
               "toolResults": [record(i, "中" * 3000, path=FILES[i]) for i in range(4)]}
    original = deepcopy(context)
    projected = project_vue_context(context, fits=lambda _: True)
    assert context == original
    assert projected["toolResults"][-1] == original["toolResults"][-1]
    assert projected["toolResults"][0]["result"]["contextOmitted"] is True
    context["toolResults"][-1]["result"]["content"] = "中" * 10000
    with pytest.raises(ValueError, match="VUE_CONTEXT_BUDGET_EXCEEDED"):
        project_vue_context(context, fits=lambda _: True)
