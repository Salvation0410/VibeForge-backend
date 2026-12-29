"""复现已有项目在预留额度处交验，隔离模型和 Spring 的不确定性。"""
import json
import logging

import pytest

from ai_service.api.schemas import GenerationRequest
from ai_service.models.base import ModelTurn, ToolCall
from ai_service.orchestration.nodes import verification
from ai_service.orchestration.vue_edit_evaluation import unconfirmed_targets
from ai_service.orchestration.vue_target_evaluation import capture_targets, evaluate_targets, pending_edits
from conftest import FakeModel, FakeToolGateway, MemoryCheckpoint
from test_vue_subgraph import make_workflow


@pytest.mark.parametrize("size, dependency, guard", [
    (26, False, False), (34, False, False), (35, False, False), (36, False, False),
    (36, True, False), (36, True, True), (34, False, True),
])
async def test_explicit_target_evidence_at_reserve(settings, caplog, monkeypatch, size, dependency, guard):
    paths = [f"src/branches/b{i:02}.js" for i in range(1, size + 1)]
    files = dict.fromkeys(paths, "active: true")

    expected = dict.fromkeys(paths, "active: false")
    observations = []
    pending = []

    async def read(path):
        return {"content": files[path]}

    targets = await capture_targets({path: (files[path], expected[path]) for path in paths}, read)

    if guard:
        # 仅实验夹具知道精确目标。独立记录审查 PASS，再让未完成项沿普通修复路径处理。
        diagnostics = verification._with_diagnostics

        def check_after_review(state, stage, update, passed, *args, **kwargs):
            outcome = diagnostics(state, stage, update, passed, *args, **kwargs)
            if stage == "quality_review" and passed:
                if pending:
                    return {**outcome, "quality_passed": False, "repair_feedback": ", ".join(pending)}
            return outcome

        monkeypatch.setattr(verification, "_with_diagnostics", check_after_review)

    class SequentialModel(FakeModel):
        async def repair(self, artifact, context):
            assert "repairWork" not in context
            pending = context["qualityReview"]["repairFeedback"].split(", ")
            assert pending == paths[34:]
            if context["toolResults"][-1]["tool"] == "file_modify":
                return ModelTurn("补读", tool_calls=[
                    ToolCall("file_read", {"relativeFilePath": path}) for path in pending
                ])
            return ModelTurn("补改", tool_calls=[
                ToolCall("file_modify", {"relativeFilePath": path, "oldContent": "active: true",
                                         "newContent": "active: false"}) for path in pending
            ])

        async def review(self, artifact, context):
            # 在真实模型投影之前观察可信工具历史，不把历史源码重新塞给审查模型。
            history = context["toolResults"]
            observations.append((len(history), unconfirmed_targets(expected, history, json.loads(artifact))))
            passed = await super().review(artifact, context)
            if guard and passed:
                pending[:] = pending_edits(await evaluate_targets(targets, json.loads(artifact), read))
            return passed

        async def generate(self, branch, context):
            count = len(context["toolResults"])
            # 先读一个无须写入的依赖，让最后一批从 67 跨到 69。
            if dependency and not count:
                return ModelTurn("核对依赖", tool_calls=[ToolCall("file_read", {"relativeFilePath": "src/App.vue"})])
            count -= int(dependency)
            if count == 2 * size:
                return ModelTurn("完成")
            path = paths[count // 2]
            return ModelTurn("盘点", tool_calls=[
                ToolCall("file_read", {"relativeFilePath": path}),
                ToolCall("file_modify", {"relativeFilePath": path, "oldContent": "active: true",
                                         "newContent": "active: false"}),
            ])

    class Gateway(FakeToolGateway):
        async def invoke(self, name, arguments, **kwargs):
            result = await super().invoke(name, arguments, **kwargs)
            if name == "file_read":
                return {"ok": True, "content": files.get(arguments["relativeFilePath"], "<template/>")}
            if name == "file_modify":
                path = arguments["relativeFilePath"]
                assert files[path] == arguments["oldContent"]
                files[path] = arguments["newContent"]
                return {"ok": True}
            if name == "vue_source_snapshot":
                result.update(truncated=True, eligibleFileCount=size, includedFileCount=24,
                              omittedFileCount=size - 24, files=[
                    {"path": p, "content": files[p], "truncated": False} for p in paths[:24]
                ])
            return result

    caplog.set_level(logging.INFO)
    cfg = settings.model_copy(update={"vue_max_tool_calls": 80, "max_repair_attempts": 3})
    gateway = Gateway(artifact_context={"exists": True})
    model = SequentialModel(reviews=[True, True])
    events = await make_workflow(cfg, model, MemoryCheckpoint(), gateway).run(GenerationRequest(
        appId="42", requestId="inventory", codeGenType="VUE_PROJECT",
        prompt=f"把 src/branches/b01.js 到 b{size}.js 每个模块里的 active: true 改为 active: false，无需图片。",
    ))
    # 只固定首次交验时的证据，不要求未来的工作流继续误报成功。
    assert observations[0] == (min(68, size * 2) + int(dependency), paths[34:])
    assert events[-1].type in {"completed", "failed"}
    assert ("reason=NEXT_REPAIR_RESERVE" in caplog.text) == (size >= 34)
    if guard and size > 34:
        assert observations[1] == (73, [])
        assert events[-1].type == "completed"
        assert events[-1].data["repairCount"] == 1
        assert files == expected
        assert sum(c["name"] == "project_build" for c in gateway.calls) == 2
        assert sum(n == "review" for n, _ in model.calls) == 2
        return
    assert [p for p in paths if files[p] != expected[p]] == observations[0][1]
    assert sum(c["name"] == "project_build" for c in gateway.calls) == 1
    assert sum(n == "review" for n, _ in model.calls) == 1


def test_evidence_is_per_target_and_latest_complete_content_wins():
    target = "src/a.js"
    expected = {target: "新 新", "src/b.js": "原值", "src/c.js": "新"}
    snapshot = {"truncated": True, "files": [
        {"path": "src/c.js", "truncated": True, "content": "新"},
        {"path": "src/b.js", "truncated": False, "content": "原值"},
    ]}

    def entry(tool, path=target, **result):
        return {"tool": tool, "arguments": {"relativeFilePath": path}, "result": result}

    # 非目标依赖、无关写入、失败和结果不明都不能抵消未完成目标。
    history = [entry("file_read", "src/App.vue", content="依赖"),
               entry("file_write", "src/d.js", ok=True), entry("file_write", ok=False), entry("file_modify")]
    assert unconfirmed_targets({}, history, snapshot) == []
    assert unconfirmed_targets(expected, history, snapshot) == [target, "src/c.js"]
    # 一次成功替换可覆盖多处，已满足目标不需要再写。
    history += [entry("file_modify", ok=True), entry("file_read", "src/c.js", content="新")]
    assert not unconfirmed_targets(expected, history, snapshot)
    history.append(entry("file_read", content="新 旧"))
    assert unconfirmed_targets(expected, history, snapshot) == [target]
    history += [entry("file_write", ok=True), entry("file_delete", ok=True)]
    assert unconfirmed_targets(expected, history, snapshot) == [target]
    history.append(entry("file_write", ok=True))
    snapshot["files"].append({"path": target, "truncated": False, "content": "旧 旧"})
    assert unconfirmed_targets(expected, history, snapshot) == [target]
