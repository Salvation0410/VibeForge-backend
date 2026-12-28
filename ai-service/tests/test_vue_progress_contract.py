"""固定初始化和阶段边界，不依赖模型调用或外部数据库。"""

import pytest

from ai_service.orchestration.events import EventEmitter
from ai_service.orchestration.subgraphs.vue import build_vue_tool_subgraph
from ai_service.orchestration.vue_tool_loop import VueLoopProgress, _postwrite_reason, initial_progress
from conftest import FakeModel, MemoryCheckpoint
from test_vue_subgraph import initial, make_workflow


def test_initial_progress_matches_required_keys():
    # 基础初始化不应伪造只有特定节点才能产生的可见性或托管证据。
    progress = initial_progress({}, "req:vue-generate", "2026-12-28T00:00:00+00:00")
    assert set(progress) == VueLoopProgress.__required_keys__
    assert {"ordinal", "next_step", "file_plan", "successful_write"} <= progress.keys()
    assert {"managed_patch", "modify_visibility_known"} <= VueLoopProgress.__optional_keys__


@pytest.mark.parametrize(
    ("node", "exists", "legacy", "first", "edit", "count"),
    [
        ("vue_agent", False, False, True, False, 1),
        ("vue_agent", True, False, False, True, 1),
        ("vue_agent", None, False, False, False, 1),
        ("vue_agent", True, True, False, False, 1),
        ("repair", False, False, False, False, 2),
        ("repair", True, True, False, False, 1),
    ],
)
async def test_stage_initialization(settings, node, exists, legacy, first, edit, count):
    workflow = make_workflow(settings, FakeModel(), MemoryCheckpoint())
    graph = build_vue_tool_subgraph(
        workflow,
        EventEmitter("subgraph-test"),
        "42:subgraph-test",
        {},
        node=node,
        legacy=legacy,
        interrupt_after=["initialize"],
    )
    context = {"currentArtifact": {"exists": exists}, "toolResults": [], "planningFeedback": "旧计划"}
    state = {**initial(), "context": context, "repair_count": 1, "tool_call_count": 17}
    # 检查真实节点的输出，避免在测试里复制初始化逻辑。
    updates = [update async for update in graph.astream(state, stream_mode="updates")]
    for update in updates:
        if "initialize" in update:
            result = update["initialize"]
            progress = result["vue_loop"]
            assert progress["initial_handoff_enabled"] is first
            assert progress["dependency_context_enabled"] is first
            assert progress["modify_batch_context_enabled"] is edit
            assert result["repair_count"] == count
            assert "tool_call_count" not in result
            assert ("planningFeedback" in result["context"]) is (node != "repair" or legacy)
            assert "toolResults" not in result["context"]
            assert "managed_patch" not in progress
            return
    pytest.fail("未观察到初始化节点输出")


@pytest.mark.parametrize(
    ("remaining", "has_next", "reads", "reason"),
    [
        (13, True, 2, None),
        (12, True, 3, "NEXT_REPAIR_RESERVE"),
        (13, True, 3, "READ_BATCH_LIMIT"),
        (5, False, 2, None),
        (4, False, 3, "LOW_TOOL_BUDGET"),
        (5, False, 3, "READ_BATCH_LIMIT"),
    ],
)
def test_postwrite_boundary_and_reason_priority(remaining, has_next, reads, reason):
    # 同批触及两个边界时，保留原预算诊断优先级。
    assert _postwrite_reason(remaining=remaining, has_next_repair=has_next, read_batches=reads) == reason
