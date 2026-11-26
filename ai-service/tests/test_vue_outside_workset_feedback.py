"""越界整批拒绝后，反馈依据已接受工作集，不接受失败响应的计划或源码。"""

from copy import deepcopy
from dataclasses import asdict

import pytest

from ai_service.models.base import ModelTurn, ToolCall
from ai_service.orchestration.vue_repair_workset import prepare_work_turn, record_work_result
from test_vue_plan_rejection_diagnostics import FILES, active_work, make_nodes, turn


@pytest.mark.parametrize("written", [False, True])
async def test_outside_batch_uses_accepted_write_state_and_executes_nothing(settings, written):
    work = active_work(written=written)
    # 同一批含合法写入和越界读取，前一个工具也不能提前执行。
    response = turn(tool_calls=[
        asdict(ToolCall("file_write", {"relativeFilePath": FILES[0], "content": "敏感源码哨兵"})),
        asdict(ToolCall("file_read", {"relativeFilePath": FILES[3]})),
    ])
    workflow, nodes, state, emitter = make_nodes(settings, work=work, response=response)
    before = deepcopy(state)
    update = await nodes["validate_turn"](state)
    assert state == before
    assert not workflow.tool_gateway.calls
    assert update["vue_loop"]["repair_work"] == work
    assert update["vue_loop"]["format_retries"] == 1
    assert update["vue_loop"]["plan_rejection"]["reason"] == "TOOL_OUTSIDE_WORKSET"
    feedback = update["context"]["repairPlanFeedback"]
    assert "allowedFiles只是建立计划的候选清单" in feedback
    assert "repairWork.activePlan.files" in feedback
    assert ("当前活动工作集尚无成功写入" in feedback) is (not written)
    assert ("当前活动工作集已有成功写入" in feedback) is written
    assert "敏感源码哨兵" not in feedback
    assert all(path not in feedback for path in FILES)
    assert not emitter.events


async def test_rejected_proposed_plan_does_not_reset_feedback_write_state(settings):
    work = active_work(written=True)
    # 拟议换集会重置局部work的写入标记，但整批越界失败后它不能成为依据。
    response = turn(repair_plan={"issueIndex": 0, "files": FILES[2:3]}, tool_calls=[
        asdict(ToolCall("file_read", {"relativeFilePath": FILES[0]})),
    ])
    _, nodes, state, _ = make_nodes(settings, work=work, response=response)
    update = await nodes["validate_turn"](state)
    assert update["vue_loop"]["repair_work"] == work
    assert "当前活动工作集已有成功写入" in update["context"]["repairPlanFeedback"]


@pytest.mark.parametrize("written", [False, True])
async def test_outside_feedback_does_not_extend_shared_format_retry_limit(settings, written):
    response = turn(tool_calls=[asdict(ToolCall("file_read", {"relativeFilePath": FILES[3]}))])
    workflow, nodes, state, _ = make_nodes(settings, retries=2, work=active_work(written=written), response=response)
    with pytest.raises(ValueError, match="VUE_REPAIR_PLAN_INVALID"):
        await nodes["validate_turn"](state)
    assert not workflow.tool_gateway.calls


async def test_prewrite_feedback_can_be_followed_by_original_set_write_and_completion(settings):
    _, nodes, state, _ = make_nodes(settings, work=active_work(written=False), response=turn(
        tool_calls=[asdict(ToolCall("file_read", {"relativeFilePath": FILES[3]}))]))
    update = await nodes["validate_turn"](state)
    assert "省略repairPlan和completedIssueIndex" in update["context"]["repairPlanFeedback"]
    work = update["vue_loop"]["repair_work"]
    work, action = prepare_work_turn(work, turn(tool_calls=[asdict(ToolCall("file_write", {
        "relativeFilePath": FILES[0], "content": "最小有效修复",
    }))]))
    assert action == "execute"
    work = record_work_result(work, {"tool": "file_write", "result": {"ok": True}})
    work, action = prepare_work_turn(work, turn(completed_issue_index=0))
    assert action == "continue" and work["completed"] == [0]


async def test_postwrite_feedback_allows_explicit_same_issue_switch_with_matching_tools(settings):
    _, nodes, state, _ = make_nodes(settings, work=active_work(written=True), response=turn(
        tool_calls=[asdict(ToolCall("file_read", {"relativeFilePath": FILES[3]}))]))
    update = await nodes["validate_turn"](state)
    assert "仍需其他文件" in update["context"]["repairPlanFeedback"]
    work, action = prepare_work_turn(update["vue_loop"]["repair_work"], turn(
        repair_plan={"issueIndex": 0, "files": FILES[2:3]},
        tool_calls=[asdict(ToolCall("file_read", {"relativeFilePath": FILES[2]}))]))
    assert action == "execute" and work["active"]["files"] == FILES[2:3]
    assert work["active_write"] is False


async def test_hard_build_replay_recovers_from_both_feedback_states_and_revalidates(settings):
    from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
    from test_vue_build_repair import BUILD, SNAPSHOT
    from test_vue_subgraph import make_workflow
    from test_subgraphs import request_for

    class Gateway(FakeToolGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if name == "project_build" and sum(c["name"] == name for c in self.calls) == 1:
                return deepcopy(BUILD)
            return result

    class Model(FakeModel):
        async def repair(self, artifact, context):
            self.calls.append(("repair", deepcopy(context)))
            work = context["repairWork"]
            feedback = context.get("repairPlanFeedback", "")
            if work["completedIssueIndexes"]:
                return ModelTurn("交回验证")
            if not work["activePlan"]:
                return ModelTurn("计划", repair_plan={"issueIndex": 0, "files": ["src/App.vue"]},
                                 tool_calls=[ToolCall("file_read", {"relativeFilePath": "src/App.vue"})])
            if work["activeWriteSucceeded"] and "当前活动工作集已有成功写入" in feedback:
                return ModelTurn("待验证", completed_issue_index=0)
            if not work["activeWriteSucceeded"] and "当前活动工作集尚无成功写入" in feedback:
                return ModelTurn("有效修复", tool_calls=[ToolCall("file_write", {
                    "relativeFilePath": "src/App.vue", "content": "修复后的实际源码",
                })])
            return ModelTurn("误读另一候选文件", tool_calls=[ToolCall("file_read", {
                "relativeFilePath": "src/SalesTrend.vue",
            })])

    model, gateway, checkpoint = Model(), Gateway(vue_source_snapshot=SNAPSHOT), MemoryCheckpoint()
    events = await make_workflow(settings, model, checkpoint, gateway).run(request_for("VUE_PROJECT"))
    assert events[-1].type == "completed"
    assert sum(e.type in {"completed", "failed"} for e in events) == 1
    assert sum(c["name"] == "project_build" for c in gateway.calls) == 2
    assert [c["name"] for c in gateway.calls if c["name"].startswith("file_")] == ["file_read", "file_write"]
    # 两次越界纠偏仍完整执行，只省去末项声明后的结束轮次。
    assert sum(name == "repair" for name, _ in model.calls) == 5
    assert "repairPlanFeedback" not in str([event.model_dump() for event in events])
